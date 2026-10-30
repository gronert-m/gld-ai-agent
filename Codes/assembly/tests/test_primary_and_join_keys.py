"""Tests for primary keys and join keys as two separate things.

The owner's specification asked for nine regressions. Each class below
names the point it proves. No model and no network: the classification
comes from a fake adapter and the key agent from the scripted
GreedySearch runner, so every test exercises the real rule, the real
measurements, the real plan, the real pandas run and the real do-file
writer. Python plans and Stata merges: the classes that prove a join's
rows run the do-file in real Stata, and they are skipped on a machine
without Stata. The fake Stata of ``stata_fakes`` stands in where a test
reads the flow and not the data.

The rule is tested in BOTH directions. A rule that refuses a real key is
as bad as a rule that allows an amount of money as a key.

CHANGED, for the file. The model now chooses the candidate universe, and
the code keeps three hard vetoes (see key_columns.py). The scripted
GreedySearch submits the universe a careful reader would before it
measures. Every end-to-end plan here is the plan of 1b1a186. The tests
that asserted what the allow list read (a role, or a refusal of a column
no veto names) are changed, and each one says why.

CHANGED (2026-09-18, flags). The owner approved: "Word checks become
flags. Only measured facts block." The tests that asserted a refusal read
from a name, a label or a role now assert a flag with the same words. The
tests of decimal values and of m:m joins still assert refusals. The prep
chat follows the same rule, because it asks key_columns: a flagged
column goes to the person's typed yes. Each changed test says so in a
note that starts with "CHANGED (2026-09-18".
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
ASSEMBLY_DIR = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ASSEMBLY_DIR))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import assembly_fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402
import link_evidence  # noqa: E402
import link_fixtures as lf  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402

STATA = stata_exec.find_stata_exe()
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")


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


class Keyboard:
    """A fake person at the keyboard who types one answer."""

    def __init__(self, answer: str = "yes"):
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(str(prompt))
        return self.answer


class Quiet:
    """A ui that shows nothing."""

    def flat_table(self, *args, **kwargs):
        pass

    def footnotes(self, *args, **kwargs):
        pass

    def styled(self, *args, **kwargs):
        pass


def assemble(root: Path, builder, stata_of, answer, *, yes: bool = True,
             runner=None, order=None, stata=None, keeps=()) -> dict:
    """Build a survey, classify it, find its keys and links, plan it.

    The path the prep pipeline takes, with a fake adapter and a scripted
    key agent in place of the two model sessions. ``stata`` is None
    (Stata does not run), "real", or a script for the in-process fake;
    ``keeps`` are the keep rules the person types.
    """
    survey = builder(root)
    stata_dir = stata_of(survey)
    out = Path(root) / f"out-{survey.name}"
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata_dir)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(answer))
    dc.write_reports(classification, out)
    reader = key_tools.DatasetReader(stata_dir)
    session = key_agent.KeySession(reader, reader.names())
    runner = runner(session) if runner else fakes.GreedySearch(session,
                                                                order=order)
    if stata == "real":
        stata_runner = stata_run.GuardedStata(survey, STATA,
                                              stata_dir=stata_dir)
    elif isinstance(stata, dict):
        stata_runner = stata_fakes.InProcessStata(root / "fake-stata", stata)
    else:
        stata_runner = None
    answers = list(keeps)
    with contextlib.redirect_stdout(io.StringIO()):
        result = assembly.run(
            survey.name, stata_dir, out, classification, runner,
            records=records, confirm=lambda lines: yes,
            ask=lambda prompt: answers.pop(0) if answers else "",
            stata=stata_runner, reader=reader, session=session, ui=Quiet())
    return {"survey": survey, "stata": stata_dir, "out": out,
            "result": result, "reader": reader, "session": session,
            "classification": classification}


def step_of(result: dict, name: str) -> dict:
    return next(s for s in result["steps"] if s["input"] == name)


def counts_of(result: dict, name: str) -> dict:
    """What the last Stata run counted for the step that reads ``name``."""
    return assembly.run_counts(assembly.last_outcome(result),
                               step_of(result, name)["n"])


def commands(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("*")]


def write_dta(path: Path, frame: pd.DataFrame, labels=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(frame, str(path), column_labels=labels or {})


# ---------------------------------------------------------------------------
# point 9 (1): subnatid2 is a unique geography lookup key
# ---------------------------------------------------------------------------


class TestAGeographyCodeKeysItsLookup(unittest.TestCase):
    """Point 9 (1). The old rule refused both crosswalk columns before
    anything was measured. subnatid2 is a GLD geography identifier, and
    in the crosswalk it is unique."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_tha,
                             lf.tha_stata_dir, lf.THA_ANSWER)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_gld_geography_names_carry_their_level(self):
        """CHANGED. The test asserted the geography role the allow list
        read from the name. The role is the model's now, so the test
        hands it in. The GLD name still names the level: that is the
        join-concept naming the owner's design keeps."""
        for name, concept in (("subnatid1", "geography_level_1"),
                              ("subnatid2", "geography_level_2"),
                              ("subnatid3", "geography_level_3"),
                              ("subnatid2_prev", "geography_level_2_prev"),
                              ("subnatidsurvey", "geography_survey_level")):
            with self.subTest(name=name):
                found = kc.decide(name, "", kc.PRIMARY_KEY, kc.CROSSWALK,
                                  role=kc.GEOGRAPHY)
                self.assertTrue(found.allowed, found.reason)
                self.assertEqual(kc.GEOGRAPHY, found.role)
                self.assertEqual(concept, found.concept)
                self.assertEqual(concept, kc.decide(
                    name, "", kc.JOIN_KEY, kc.CROSSWALK).concept)

    def test_a_gld_geography_label_passes_the_vetoes(self):
        """CHANGED. The test asserted that the label gave ``v5`` the
        geography role. The model reads the label now. No veto stops
        the column."""
        found = kc.decide("v5", "Subnational ID at the second "
                                "administrative level")
        self.assertTrue(found.allowed, found.reason)
        self.assertEqual("", found.role)

    def test_the_crosswalk_key_is_measured_unique(self):
        record = next(k for k in self.built["result"]["keys"]
                      if k["dataset"] == lf.THA_CROSSWALK)
        self.assertEqual(["subnatid2"], record["key"])
        self.assertEqual(["subnatid2"], record["primary_key"])
        self.assertTrue(record["unique"])
        self.assertEqual(77, record["rows"])
        self.assertEqual("unique_primary_key_found", record["status"])
        self.assertEqual("crosswalk", record["grain"])

    def test_the_previous_code_is_measured_and_is_not_unique(self):
        answer = json.loads(self.built["session"].dispatch(
            "measure_key", {"dataset": lf.THA_CROSSWALK,
                            "columns": ["subnatid2_prev"]}))
        self.assertEqual(77, answer["rows"])
        self.assertEqual(76, answer["distinct"])
        self.assertFalse(answer["unique"])


# ---------------------------------------------------------------------------
# point 9 (2): cwd -> subnatid2 is measured as m:1
# ---------------------------------------------------------------------------


class TestTheLinkIsMeasured(unittest.TestCase):
    """Point 9 (2) and point 5. measure_link reads a join whose key has
    another name on each side, and it returns counts only."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        survey = lf.build_tha(Path(cls._tmp.name))
        cls.reader = key_tools.DatasetReader(lf.tha_stata_dir(survey))
        cls.link = key_tools.measure_link(cls.reader, lf.THA_MASTER_FILE,
                                          ["cwd"], lf.THA_CROSSWALK,
                                          ["subnatid2"])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_counts_on_each_side(self):
        link = self.link
        rows = len(lf.tha_survey_frame())
        self.assertEqual(rows, link["rows_a"])
        self.assertEqual(76, link["distinct_a"])
        self.assertFalse(link["unique_a"])
        self.assertEqual(77, link["rows_b"])
        self.assertEqual(77, link["distinct_b"])
        self.assertTrue(link["unique_b"])
        self.assertEqual(0, link["rows_with_a_missing_key_value_a"])
        self.assertEqual(0, link["rows_with_a_missing_key_value_b"])

    def test_the_overlap_and_the_cardinality(self):
        link = self.link
        self.assertEqual(76, link["distinct_shared"])
        self.assertEqual(link["rows_a"], link["matched_rows_a"])
        self.assertEqual(0, link["unmatched_rows_a"])
        self.assertEqual(76, link["matched_rows_b"])
        self.assertEqual(1, link["unmatched_rows_b"])
        self.assertEqual("m:1", link["cardinality"])
        self.assertTrue(link["names_differ"])

    def test_the_types_and_the_leading_zeros_are_compared(self):
        pair = self.link["columns"][0]
        self.assertEqual(("cwd", "subnatid2"),
                         (pair["column_a"], pair["column_b"]))
        self.assertFalse(pair["one_side_is_text_and_the_other_a_number"])
        self.assertFalse(pair["leading_zeros_differ"])

    def test_a_text_code_with_zeros_meets_a_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_dta(folder / "a.dta", pd.DataFrame(
                {"code": [f"0{n}" for n in range(1, 10)] * 2}))
            write_dta(folder / "b.dta", pd.DataFrame(
                {"id": list(range(1, 10))}))
            found = key_tools.measure_link(key_tools.DatasetReader(folder),
                                           "a.dta", ["code"], "b.dta", ["id"])
        pair = found["columns"][0]
        self.assertTrue(pair["one_side_is_text_and_the_other_a_number"])
        self.assertTrue(pair["leading_zeros_differ"])
        self.assertEqual(9, found["distinct_shared"])
        self.assertEqual("m:1", found["cardinality"])

    def test_compare_columns_takes_two_names(self):
        found = key_tools.compare_columns(self.reader, lf.THA_MASTER_FILE,
                                          lf.THA_CROSSWALK, "cwd",
                                          "subnatid2")
        self.assertEqual(("cwd", "subnatid2"),
                         (found["column_a"], found["column_b"]))
        self.assertEqual(76, found["distinct_values_shared"])

    def test_no_value_leaves(self):
        """The two sentinels sit in the data of the columns measured
        here, so a returned value would show them."""
        for column in ("remark", "baht"):
            found = key_tools.measure_link(self.reader, lf.THA_MASTER_FILE,
                                           [column], lf.THA_MASTER_FILE,
                                           [column])
            text = json.dumps(found, default=str)
            self.assertNotIn(lf.SENTINEL_TEXT, text)
            self.assertNotIn(str(lf.SENTINEL_NUMBER), text)

    def test_the_two_sides_must_have_the_same_length(self):
        with self.assertRaises(ValueError):
            key_tools.measure_link(self.reader, lf.THA_MASTER_FILE,
                                   ["cwd", "reg"], lf.THA_CROSSWALK,
                                   ["subnatid2"])


# ---------------------------------------------------------------------------
# point 9 (3): differently named join columns, in Python and in Stata code
# ---------------------------------------------------------------------------


class TestTheThaCaseEndToEnd(unittest.TestCase):
    """Point 9 (3), with points 1, 4 and the screen. The prep run on the
    THA fixture plans lfs461.dta[cwd] -> crosswalk[subnatid2] as m:1,
    the do-file renames the crosswalk's key before it merges, and Stata
    runs it. The person keeps every row here, 1 2 3, so the crosswalk's
    new province stays in the dataset."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_tha,
                             lf.tha_stata_dir, lf.THA_ANSWER,
                             stata="real" if STATA else None,
                             keeps=("1 2 3",))
        cls.result = cls.built["result"]
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_master_is_the_survey_file(self):
        """The crosswalk is a table, and the new first master rule says
        so: a survey file comes before a lookup or crosswalk table."""
        self.assertEqual(lf.THA_MASTER_FILE, self.result["master"])
        self.assertEqual(["ea", "hhno", "mem_no"], self.result["master_key"])
        self.assertIn("it is a survey file",
                      self.built["classification"]["master_rule"])
        self.assertEqual([], self.built["classification"]["own_words"])

    def test_the_plan_joins_cwd_to_subnatid2_m1(self):
        step = step_of(self.result, lf.THA_CROSSWALK)
        self.assertEqual("merge", step["operation"])
        self.assertEqual(["cwd"], step["left_key"])
        self.assertEqual(["subnatid2"], step["right_key"])
        self.assertEqual(["cwd"], step["key"])
        self.assertEqual("m:1", step["expected"])
        self.assertEqual([], self.result["left_out"])

    def test_the_link_record_has_the_specified_shape(self):
        link = step_of(self.result, lf.THA_CROSSWALK)["link"]
        self.assertEqual(lf.THA_MASTER_FILE, link["left_dataset"])
        self.assertEqual(["cwd"], link["left_key"])
        self.assertEqual(lf.THA_CROSSWALK, link["right_dataset"])
        self.assertEqual(["subnatid2"], link["right_key"])
        self.assertEqual("m:1", link["expected_cardinality"])
        self.assertIn("gen subnatid2 = cwd", link["evidence"])
        self.assertIn("Programs", link["evidence"])
        self.assertEqual("join_key_names_differ", link["status"])

    def test_the_dataset_identity_carries_grain_key_and_candidates(self):
        master = next(k for k in self.result["keys"]
                      if k["dataset"] == lf.THA_MASTER_FILE)
        self.assertEqual("person", master["grain"])
        self.assertEqual(["ea", "hhno", "mem_no"], master["primary_key"])
        self.assertIn({"concept": "geography_level_2", "columns": ["cwd"]},
                      master["link_candidates"])

    def test_a_key_column_is_still_a_link_candidate(self):
        """The agent can put cwd into the person file's primary key. cwd must
        still be offered as the geography_level_2 link, or the link to the
        crosswalk depends on which columns the agent chose for the key."""
        # The run's own session: it carries the classification roles and the
        # do-file evidence that give cwd its geography concept.
        session = self.built["session"]
        found = session.link_candidates(
            lf.THA_MASTER_FILE, ["reg", "cwd", "ea", "hhno", "mem_no"])
        self.assertIn({"concept": "geography_level_2", "columns": ["cwd"]},
                      found)

    @needs_stata
    def test_stata_joins_every_survey_row(self):
        """CHANGED. This was test_python_joins_every_survey_row and read
        the pandas run. Stata's counts give the same numbers: every survey
        row matched, and one crosswalk row, the new province, unmatched."""
        counts = counts_of(self.result, lf.THA_CROSSWALK)
        rows = len(lf.tha_survey_frame())
        self.assertEqual(rows, counts["merge3"])
        self.assertEqual(0, counts["merge1"])
        self.assertEqual(1, counts["merge2"])
        self.assertEqual(rows + 1, counts["kept"])
        self.assertEqual(rows + 1,
                         self.result["stata"]["final_run"]["final"]["rows"])

    @needs_stata
    def test_the_saved_dataset_carries_the_previous_code_on_each_row(self):
        """CHANGED. The file read is the one Stata saved in the durable
        Work folder, not the one the pandas run saved beside the
        reports."""
        frame, _ = key_tools._read_dta(Path(self.result["saved"]))
        self.assertNotIn("subnatid2", list(frame.columns))
        self.assertIn("subnatid2_prev", list(frame.columns))
        survey_rows = frame[frame["ea"].notna()]
        self.assertTrue((survey_rows["subnatid2_prev"].astype(int)
                         == survey_rows["cwd"].astype(int)).all())
        only = frame[frame["ea"].isna()]
        self.assertEqual([lf.THA_NEW_CODE], list(only["cwd"].astype(int)))
        self.assertEqual([lf.THA_PARENT_CODE],
                         list(only["subnatid2_prev"].astype(int)))

    def test_the_do_file_renames_the_using_key_before_the_merge(self):
        lines = commands(self.text)
        # CHANGED (2026-09-19, the template's locals): the raw file is read
        # through path_in_stata, where it was read through `raw'.
        use = lines.index(f'use "`path_in_stata\'/{lf.THA_CROSSWALK}", clear')
        rename = lines.index("rename subnatid2 cwd")
        save = lines.index('save "`using1\'"')
        merge = lines.index('merge m:1 cwd using "`using1\'"')
        self.assertLess(use, rename)
        self.assertLess(rename, save)
        self.assertLess(save, merge)

    def test_the_do_file_is_the_text_the_plan_gives(self):
        """The plan stored on disk gives back the do-file text, the link
        sentence, its measured overlap and the keep rule included.
        run_assembly_do relies on this to know the do-file still matches
        the plan.

        CHANGED. The third argument was the reports folder, where the
        pandas run saved the dataset. It is the durable Work folder now,
        where Stata saves it.

        CHANGED (2026-09-19, the template's locals). The second argument is
        the raw folder in its resolved spelling, which assembly.run writes
        into path_in_stata, the same spelling as the save folder. The
        assertion is the same."""
        import prep_tools  # noqa: PLC0415
        from short_paths import resolved  # noqa: PLC0415

        self.assertIn("rename subnatid2 cwd", self.text)
        plan = prep_tools.plan_of(json.loads(
            (self.built["out"] / assembly.JSON_NAME).read_text()))
        expected = assembly.do_file_text(plan, resolved(self.built["stata"]),
                                         Path(self.result["save_dir"]),
                                         self.result["survey"], stamp="-")
        self.assertEqual(prep_tools._without_stamp(expected),
                         prep_tools._without_stamp(self.text))

    def test_the_guard_accepts_the_do_file(self):
        """run_assembly_do takes the final save out and lets the runner
        save to the durable Work folder, and lints the rest, so the rest
        is what the guard must accept.

        CHANGED. The test took the final save out by hand. assembly.do now
        also holds the capture mkdir lines that create the save folder for
        a run by hand, and the guard takes those out with the final save.
        The test therefore calls stata_run.code_to_run, the function that
        run_assembly_do calls. The lint assertion is the same."""
        import stata_exec  # noqa: PLC0415
        import stata_run  # noqa: PLC0415

        # CHANGED (2026-09-19): the final save names "`path_prep'/assembly",
        # where it named `out'. It is stata_run.FINAL_SAVE.
        final_save = stata_run.FINAL_SAVE
        code, refusal = stata_run.code_to_run(self.text)
        self.assertEqual("", refusal)
        self.assertEqual(1, self.text.split("\n").count(final_save))
        self.assertNotIn(final_save, code)
        self.assertEqual([], stata_exec.lint(code))

    def test_a_multi_column_rename_is_one_stata_command(self):
        step = {"operation": "merge", "key": ["a", "b"],
                "left_key": ["a", "b"], "right_key": ["x", "y"]}
        self.assertEqual("rename (x y) (a b)",
                         assembly._rename_command(
                             assembly.renamed_keys(step)))

    def test_the_screen_shows_the_link_and_its_evidence(self):
        row = next(r for r in self.result["rows"]
                   if r["input"] == lf.THA_CROSSWALK)
        self.assertEqual("cwd = subnatid2", row["key"])
        note = self.result["notes"][row["note"] - 1]
        self.assertIn("gen subnatid2 = cwd", note)
        self.assertIn("76 distinct value(s) are on both sides", note)
        self.assertIn("subnatid2 becomes cwd", note)
        self.assertIn("another name", self.result["review_reason"])


# ---------------------------------------------------------------------------
# point 9 (4) and (5): an industry code keys its lookup, never a person
# ---------------------------------------------------------------------------


class TestAnIndustryCodeDependsOnTheContext(unittest.TestCase):
    """Point 9 (4) and (5), and point 2. The same industry code is
    refused as a person key, allowed as the key of an industry lookup,
    and allowed as a repeating join key in a person file."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_industry,
                             lf.ind_stata_dir, lf.IND_ANSWER,
                             stata="real" if STATA else None,
                             keeps=("1 3",))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_rule_by_purpose_and_role(self):
        """CHANGED (2026-09-18, flags). The primary key of a survey file
        and of a lookup of another kind were refused with "never
        identifies a person". Both are allowed now and carry DOMAIN_FLAG;
        the lookups of its own kind carry no flag."""
        for name, label, domain_lookup, other_lookup in (
                ("isic4", "ISIC code", kc.INDUSTRY_LOOKUP,
                 kc.OCCUPATION_LOOKUP),
                ("isco08", "ISCO occupation code", kc.OCCUPATION_LOOKUP,
                 kc.INDUSTRY_LOOKUP),
                ("educat7", "Education level", kc.EDUCATION_LOOKUP,
                 kc.GEOGRAPHY_LOOKUP)):
            with self.subTest(name=name):
                person = kc.decide(name, label, kc.PRIMARY_KEY,
                                   kc.OBSERVATIONAL)
                self.assertTrue(person.allowed)
                self.assertEqual([kc.DOMAIN_FLAG],
                                 [f.kind for f in person.flags])
                self.assertIn("rarely identifies a person",
                              kc.flag_text(person))
                for lookup in (domain_lookup, kc.LOOKUP):
                    found = kc.decide(name, label, kc.PRIMARY_KEY, lookup)
                    self.assertTrue(found.allowed)
                    self.assertEqual((), found.flags)
                other = kc.decide(name, label, kc.PRIMARY_KEY, other_lookup)
                self.assertTrue(other.allowed)
                self.assertEqual([kc.DOMAIN_FLAG],
                                 [f.kind for f in other.flags])
                # CHANGED. The role was the one the domain words read. It
                # is the model's role now, and the concept follows it.
                role = {"isic4": kc.INDUSTRY_CODE,
                        "isco08": kc.OCCUPATION_CODE,
                        "educat7": kc.EDUCATION_CODE}[name]
                joins = kc.decide(name, label, kc.JOIN_KEY, kc.OBSERVATIONAL,
                                  role=role)
                self.assertTrue(joins.allowed)
                self.assertEqual(role, joins.role)
                self.assertEqual(kc.DOMAIN_OF_ROLE[role], joins.concept)

    def test_the_agent_keys_a_person_on_it_only_with_a_reason(self):
        """CHANGED (2026-09-18, flags). Was
        test_the_agent_cannot_key_a_person_on_it, which asserted a
        refusal and no measurement. The industry code carries the domain
        flag now: it is measured, the answer names the flag, and
        submit_key refuses the key until the model gives a reason."""
        session = self.built["session"]
        before = session.measurement_count
        answer = json.loads(session.dispatch("measure_key", {
            "dataset": lf.IND_PERSONS, "columns": ["hhid", "isic_code"]}))
        self.assertEqual(before + 1, session.measurement_count)
        self.assertEqual(["isic_code"], [r["column"] for r in
                                         answer["flagged_columns"]])
        self.assertIn("rarely identifies a person",
                      answer["flagged_columns"][0]["flags"][0])
        refused = session.dispatch("submit_key", {
            "dataset": lf.IND_PERSONS, "columns": ["hhid", "isic_code"],
            "level": "person"})
        self.assertIn("isic_code: flag, ", refused)
        self.assertEqual(["hhid", "pid"],
                         session.submissions[lf.IND_PERSONS]["key"])

    def test_it_keys_the_industry_lookup(self):
        record = next(k for k in self.result["keys"]
                      if k["dataset"] == lf.IND_LOOKUP)
        self.assertEqual(["isic4"], record["key"])
        self.assertEqual("unique_primary_key_found", record["status"])
        self.assertEqual("industry", record["grain"])
        person = next(k for k in self.result["keys"]
                      if k["dataset"] == lf.IND_PERSONS)
        self.assertEqual(["hhid", "pid"], person["key"])

    def test_a_repeating_person_code_joins_the_unique_lookup(self):
        step = step_of(self.result, lf.IND_LOOKUP)
        self.assertEqual(["isic_code"], step["left_key"])
        self.assertEqual(["isic4"], step["right_key"])
        self.assertEqual("m:1", step["expected"])
        self.assertIn("industry lookup",
                      step["link"]["evidence"])

    @needs_stata
    def test_stata_matches_every_person_to_the_lookup(self):
        """CHANGED. The matched and unmatched rows were read from the
        pandas run inside the test above. Stata counts them now, in a
        test of their own that needs Stata."""
        counts = counts_of(self.result, lf.IND_LOOKUP)
        self.assertEqual(len(lf.ind_persons_frame()), counts["merge3"])
        self.assertEqual(0, counts["merge1"])
        self.assertEqual("assembled", self.result["status"])


# ---------------------------------------------------------------------------
# point 9 (6): amounts and housing payments are never identifiers
# ---------------------------------------------------------------------------


class TestAnAmountIsFlaggedAndADecimalIsNeverAKey(unittest.TestCase):
    """Point 9 (6) and point 7. The label's meaning overrides an
    identifier-like name, and the values refuse a column in any
    language.

    CHANGED (2026-09-18, flags). The class was TestAnAmountIsNeverAKey.
    Its helper ``refuse`` asserted that no purpose allowed the column.
    The helper is ``flagged`` now: every purpose allows the column, and it
    carries the money flag. The decimal values still refuse a column."""

    def flagged(self, name, label="", **options):
        for purpose in kc.PURPOSES:
            found = kc.decide(name, label, purpose, **options)
            self.assertTrue(found.allowed, found.reason)
            self.assertIn(kc.MONEY_FLAG, [f.kind for f in found.flags],
                          f"{name} has no money flag for {purpose}")
        return kc.decide(name, label, **options)

    def test_the_tha_amount_columns_are_flagged(self):
        """CHANGED (2026-09-18, flags). Was
        test_the_tha_amount_columns_are_refused. The same words are in
        the flag."""
        rate = self.flagged("baht", lf.THA_LABELS["baht"])
        self.assertRegex(kc.flag_text(rate), "amount of money|rate|currency")
        house = self.flagged("house", lf.THA_LABELS["house"])
        self.assertIn("currency", kc.flag_text(house))

    def test_the_old_false_positives_are_gone(self):
        """At the old commit baht was a period and house a household."""
        self.assertNotEqual(kc.PERIOD, kc.decide(
            "baht", lf.THA_LABELS["baht"]).role)
        self.assertNotEqual(kc.HOUSEHOLD, kc.decide(
            "house", lf.THA_LABELS["house"]).role)

    def test_the_label_decides_in_other_currencies(self):
        """CHANGED (2026-09-18, flags). Each label now gives the money
        flag in place of a refusal."""
        for name, label in (("hh_rent", "rent paid (rupees)"),
                            ("pay", "Monthly pay (pesos)"),
                            ("hhno2", "Amount received from the household"),
                            ("sl_no", "Value of the harvest (naira)"),
                            ("round2", "Daily earnings per day"),
                            ("id3", "Transfers received in US$"),
                            ("house_no", "Price of the dwelling (euros)")):
            with self.subTest(name=name):
                self.flagged(name, label)

    def test_a_name_alone_still_works_when_the_label_agrees(self):
        """CHANGED. The role was the household role the allow list read.
        No veto stops the column, and the model gives the role."""
        found = kc.decide("house", "House number")
        self.assertTrue(found.allowed, found.reason)
        self.assertEqual("", found.role)

    def test_a_dwelling_characteristic_is_left_to_the_model(self):
        """CHANGED. At 1b1a186 a characteristic of the dwelling was a
        refusal of its own. It is not one of the three hard vetoes of the
        owner's design: its values are codes, it names no money, and it is
        not a characteristic of the person. The model keeps it out of the
        universe. A dwelling amount is still refused, by veto (c).

        CHANGED (2026-09-18, flags). The dwelling amount carries the money
        flag in place of a refusal, and the three other columns carry no
        flag."""
        for name, label in (("hh_rooms", "Number of rooms in the dwelling"),
                            ("dwell_code", "Type of dwelling"),
                            ("roof", "")):
            with self.subTest(name=name):
                self.assertTrue(kc.decide(name, label).allowed)
                self.assertEqual((), kc.decide(name, label).flags)
        self.flagged("dwell_rent", "Rent of the dwelling")
        self.assertTrue(kc.decide("dwellno", "Dwelling number").allowed)

    def test_the_values_refuse_a_decimal_column_in_any_language(self):
        frame = pd.DataFrame({"hhid": [1001.5, 1002.25, 1003.0]})
        profile = key_tools.column_profile(frame, "hhid")
        found = kc.decide("hhid", "Identifiant du ménage", profile=profile)
        self.assertFalse(found.allowed)
        self.assertIn("fractional part", found.reason)

    def test_the_values_flag_an_amount_whose_label_is_not_english(self):
        """CHANGED (2026-09-18, flags). Was
        test_the_values_refuse_an_amount_whose_label_is_not_english. The
        spread test is an inference about the values, not a count, so it
        gives the quantity flag and the column is allowed."""
        amounts = [500 * (1 + (n * 37) % 180) for n in range(200)]
        frame = pd.DataFrame({"menage_no": amounts})
        profile = key_tools.column_profile(frame, "menage_no")
        found = kc.decide("menage_no", "Montant du loyer mensuel",
                          profile=profile)
        self.assertTrue(found.allowed)
        self.assertEqual([kc.QUANTITY_FLAG], [f.kind for f in found.flags])
        self.assertIn("continuous quantity", kc.flag_text(found))

    def test_the_values_never_refuse_a_real_identifier(self):
        """The direction that must not block correct work."""
        cases = {
            "a unique 12-digit household id": [100000000001 + 7919 * n
                                               for n in range(500)],
            "a dense serial": list(range(1, 501)) * 2,
            "a psu code": [101 + n % 800 for n in range(1000)],
            "an id stored as a whole float": [float(1001 + n)
                                              for n in range(300)],
            "a region code": [1 + n % 5 for n in range(300)],
            "codes that are all round": [10 * (1 + n % 97)
                                         for n in range(300)],
            "a sparse five-digit id": [10000 + (n * 7919) % 90000
                                       for n in range(300)],
        }
        # CHANGED (2026-09-18, flags). The test also asserts that no flag
        # marks these identifiers, which is stronger: the spread test is a
        # flag now, and a false flag would ask the model for a reason.
        for case, values in cases.items():
            with self.subTest(case=case):
                frame = pd.DataFrame({"hhid": values})
                profile = key_tools.column_profile(frame, "hhid")
                found = kc.decide("hhid", "Household identifier",
                                  profile=profile)
                self.assertTrue(found.allowed, found.reason)
                self.assertEqual((), found.flags)

    def test_the_labels_found_on_this_machine_are_read_right(self):
        """Four labels from the local survey files, where an earlier draft
        of the new words got it wrong. The direction that must not block
        correct work, and the direction that must not let a question in.
        """
        for name, label in (("hhid", "rank of (rand) by a09"),
                            ("ea_code", "EA code (Dong Da)"),
                            ("state_cd", "State code")):
            with self.subTest(label=label):
                found = kc.decide(name, label)
                self.assertTrue(found.allowed, found.reason)
        # CHANGED. s74_1 and v12 were refused because no word list
        # explained them. No hard veto names a yes/no question or a state
        # of health, so the model keeps them out of the universe. The
        # income in Spanish is still refused, by its decimal values.
        for name, label in (("s74_1", "was [name] a beneficiary of parish "
                                      "Development Model Programme?"),
                            ("v12", "State of health")):
            with self.subTest(label=label):
                self.assertTrue(kc.decide(name, label).allowed)
        profile = key_tools.column_profile(pd.DataFrame(
            {"y": [1520.5, 88.25, 300.0]}), "y")
        self.assertFalse(kc.decide("ytothg", "Ingreso total del hogar",
                                   profile=profile).allowed)

    def test_the_profile_holds_counts_and_no_value(self):
        frame = pd.DataFrame({"x": [lf.SENTINEL_NUMBER, 1.5, 3.0]})
        profile = key_tools.column_profile(frame, "x")
        self.assertNotIn(str(lf.SENTINEL_NUMBER), json.dumps(profile))
        self.assertEqual(1, profile["fractional_values"])

    def test_the_tha_session_flags_both_columns(self):
        """CHANGED. The session now measures only a universe the model
        submitted. The test submits a universe that puts baht and house in
        as identifiers, as a careless model might, and the vetoes still
        refuse both. That is a harder test than the old one.

        CHANGED (2026-09-18, flags). Was
        test_the_tha_session_refuses_both_columns. baht and house hold
        whole numbers, so no measured fact blocks them: they are usable,
        each measurement names the money flag, and submit_key asks for a
        reason. The weight holds decimals and stays refused."""
        with tempfile.TemporaryDirectory() as tmp:
            survey = lf.build_tha(Path(tmp))
            reader = key_tools.DatasetReader(lf.tha_stata_dir(survey))
            session = key_agent.KeySession(reader, reader.names())
            session.dispatch("submit_universe", {
                "dataset": lf.THA_MASTER_FILE, "variables": [
                    {"variable": "hhno", "role": kc.HOUSEHOLD,
                     "reason": "household number"},
                    {"variable": "baht", "role": kc.PERIOD,
                     "reason": "per hour, day, week, month"},
                    {"variable": "house", "role": kc.HOUSEHOLD,
                     "reason": "the name says house"},
                    {"variable": "weight", "role": kc.INTERVIEW,
                     "reason": "the label says weight"}]})
            allowed = session.allowed_names(lf.THA_MASTER_FILE)
            self.assertEqual(["hhno", "baht", "house"], allowed)
            for column in ("baht", "house"):
                answer = json.loads(session.dispatch("measure_key", {
                    "dataset": lf.THA_MASTER_FILE, "columns": [column]}))
                self.assertIn("money", json.dumps(answer["flagged_columns"]))
                refused = session.dispatch("submit_key", {
                    "dataset": lf.THA_MASTER_FILE, "columns": [column],
                    "level": "person"})
                self.assertIn(f"{column}: flag, ", refused)
            self.assertEqual(2, session.measurement_count)
            self.assertIn("weight is refused", session.dispatch(
                "measure_key", {"dataset": lf.THA_MASTER_FILE,
                                "columns": ["weight"]}))
            self.assertEqual({}, session.submissions)


# ---------------------------------------------------------------------------
# point 9 (7): a refused, unmeasured candidate is never reported as measured
# ---------------------------------------------------------------------------


def build_refused_only(root: Path) -> Path:
    """A survey whose second file holds no allowed key column at all."""
    survey = Path(root) / "REF_2026_LFS"
    stata = survey / "REF_2026_LFS_V01_M" / "Data" / "Stata"
    write_dta(stata / "persons.dta", pd.DataFrame(
        {"hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2], "age": [30, 5, 40, 8]}),
        {"hhid": "Household identifier", "pid": "Person line number",
         "age": "Age in years"})
    write_dta(stata / "extras.dta", pd.DataFrame(
        {"age": [30, 5, 40], "wage": [100.5, 0.0, 250.25],
         "v9": [1, 2, 3]}),
        {"age": "Age in years", "wage": "Monthly wage", "v9": "Some answer"})
    return survey


REFUSED_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "extras.dta", "classification": "labor",
     "concepts": ["age", "wage payment", "an answer"],
     "note": "Extra answers."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "demog",
     "concepts": ["age", "household and person keys", "the roster"],
     "note": "The roster."}]}


class TestAStatusSaysWhatWasMeasured(unittest.TestCase):
    """Point 9 (7) and point 6. A dataset whose every column was refused
    is not reported as a dataset whose keys were measured and found not
    unique. Nothing was measured."""

    # CHANGED. The scripted agent proposes age and wage as the universe
    # of extras.dta, as a careless model might, and the vetoes stop both.
    # At 1b1a186 the allow list refused every column of the file, v9
    # included. No hard veto names "Some answer", so v9 is the model's
    # call now, and this model leaves it out.
    #
    # CHANGED (2026-09-18, flags). age left the universe. It carries a
    # flag now, which never stops a column, so a careless model could key
    # extras.dta on age with a reason. The status this class tests needs a
    # universe that a measured fact blocks whole: wage holds decimals.
    EXTRAS_UNIVERSE = [
        {"variable": "wage", "role": kc.INTERVIEW,
         "reason": "a number per record"}]

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(
            Path(cls._tmp.name), build_refused_only,
            lambda s: s / "REF_2026_LFS_V01_M" / "Data" / "Stata",
            REFUSED_ANSWER,
            runner=lambda session: fakes.GreedySearch(
                session, universe={"extras.dta": cls.EXTRAS_UNIVERSE}))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_key_record_says_no_allowed_candidate(self):
        """CHANGED. The refused list was age, wage and v9. It is age and
        wage: the agent proposed those two and the vetoes stopped both.
        No veto names v9 ("Some answer"), so it is the model's call, and
        this model left it out (see EXTRAS_UNIVERSE).

        CHANGED (2026-09-18, flags). The refused list and the universe
        are wage alone (see EXTRAS_UNIVERSE), and the row's field "veto"
        is "block"."""
        record = next(k for k in self.result["keys"]
                      if k["dataset"] == "extras.dta")
        self.assertEqual("no_allowed_candidate", record["status"])
        self.assertEqual([], record["key"])
        self.assertEqual(0, record["allowed_candidates"])
        self.assertEqual(["wage"],
                         [r["column"] for r in
                          record["refused_before_measurement"]])
        self.assertEqual([], record["rejected"])
        self.assertEqual(["wage"],
                         [row["variable"] for row in record["universe"]])
        self.assertTrue(all(row["block"] for row in record["universe"]))

    def test_the_plan_says_why_and_claims_no_measurement(self):
        """CHANGED (2026-09-19, every U dataset needs a join). extras.dta
        was left out with the status no_allowed_candidate. A U dataset is
        never left out now: it has no join, the plan is incomplete, and
        the reason carries the key status and why."""
        self.assertEqual([], self.result["left_out"])
        gone = self.result["no_join"][0]
        self.assertEqual("extras.dta", gone["dataset"])
        self.assertEqual("no_join", gone["status"])
        self.assertIn("status no_allowed_candidate", gone["reason"])
        self.assertIn("refused as a key column before anything was measured",
                      gone["reason"])
        text = json.dumps(self.result) + (self.built["out"]
                                          / assembly.MD_NAME).read_text()
        self.assertNotIn("no unique ID key was found", text)
        self.assertNotIn("No unique ID key was found", text)

    def test_the_do_file_carries_the_same_status(self):
        """CHANGED (2026-09-19). The line said "is left out of the plan";
        it says "has no join", with the same key status.

        CHANGED (2026-10-29, a dataset with no join is left out). The
        line started "* NO JOIN. extras.dta has no join". It is at the
        top of the do-file now, with the same status."""
        text = Path(self.result["do_file"]).read_text()
        self.assertIn("* extras.dta is left out: it has no join to the "
                      "master, status no_join: its key step stopped with "
                      "status no_allowed_candidate", text)

    def test_an_agent_that_measured_nothing_says_so(self):
        """CHANGED. A model that says nothing now submits no universe
        either, so the status is no_universe_from_model and not
        candidates_not_measured: nothing was a candidate. The old status
        keeps its meaning for a model that submitted a universe and
        measured none of it, which the second half checks."""
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), lf.build_tha, lf.tha_stata_dir,
                             lf.THA_ANSWER,
                             runner=lambda session: fakes.SaysNothing())
        statuses = {k["dataset"]: k["status"]
                    for k in built["result"]["keys"]}
        self.assertEqual({lf.THA_MASTER_FILE: "no_universe_from_model",
                          lf.THA_CROSSWALK: "no_universe_from_model"},
                         statuses)
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), lf.build_tha, lf.tha_stata_dir,
                             lf.THA_ANSWER,
                             runner=lambda session:
                             fakes.SubmitsUniverseOnly(session))
        statuses = {k["dataset"]: k["status"]
                    for k in built["result"]["keys"]}
        self.assertEqual({lf.THA_MASTER_FILE: "candidates_not_measured",
                          lf.THA_CROSSWALK: "candidates_not_measured"},
                         statuses)
        self.assertIn("measured none", built["result"]["reason"])

    def test_a_key_measured_and_not_unique_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(
                Path(tmp), lf.build_tha, lf.tha_stata_dir, lf.THA_ANSWER,
                runner=lambda session: fakes.GreedySearch(
                    session, order={lf.THA_CROSSWALK: ["subnatid2_prev"]},
                    submit_when_not_unique=False))
        record = next(k for k in built["result"]["keys"]
                      if k["dataset"] == lf.THA_CROSSWALK)
        self.assertEqual("candidates_measured_not_unique", record["status"])
        # CHANGED (2026-09-19, every U dataset needs a join). The
        # crosswalk was left out with the key status. It has no join now,
        # and the no-join reason carries the key status and why.
        gone = built["result"]["no_join"][0]
        self.assertEqual("no_join", gone["status"])
        self.assertIn("status candidates_measured_not_unique",
                      gone["reason"])
        self.assertIn("none of them identifies its rows", gone["reason"])

    def test_the_old_words_are_read_as_what_they_meant(self):
        self.assertEqual("candidates_not_measured",
                         key_agent.key_status({"status": "no_key_found"}))
        self.assertEqual("candidates_measured_not_unique",
                         key_agent.key_status({"status": "no_key_found",
                                               "rejected": [{"key": ["a"]}]}))
        self.assertEqual("unique_primary_key_found",
                         key_agent.key_status({"status": "unique"}))


# ---------------------------------------------------------------------------
# point 9 (8): every m:m proposal is rejected
# ---------------------------------------------------------------------------


class TestEveryManyToManyIsRefused(unittest.TestCase):
    """Point 9 (8). m:m pairs every row of one side with every row of the
    other and invents rows. The measurement, the link proposal, the plan,
    the run and the prep chat each refuse it."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_tha,
                             lf.tha_stata_dir, lf.THA_ANSWER)
        cls.reader = cls.built["reader"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_measurement_calls_it_m_to_m(self):
        found = key_tools.measure_link(self.reader, lf.THA_MASTER_FILE,
                                       ["cwd"], lf.THA_CROSSWALK,
                                       ["subnatid2_prev"])
        self.assertFalse(found["unique_a"])
        self.assertFalse(found["unique_b"])
        self.assertEqual("m:m", found["cardinality"])
        status, reason = key_agent._link_status(found)
        self.assertEqual("unsafe_many_to_many", status)
        self.assertIn("m:m", reason)

    def test_the_plan_never_makes_an_m_to_m_link(self):
        """CHANGED (2026-09-19, the key agent decides each merge). The
        test handed build_plan an m:m link, and the plan left the
        crosswalk out. build_plan reads no link now: it reads the join
        the key agent submitted. So the test holds the three places an
        m:m join could enter: submit_join refuses it with its counts, an
        m:m link handed to build_plan makes no step, and a key record
        that carries an m:m join makes no step either: the plan names the
        dataset in no_join."""
        result = self.built["result"]
        session = self.built["session"]
        answer = session.dispatch("submit_join", {
            "dataset": lf.THA_CROSSWALK, "master_columns": ["cwd"],
            "columns": ["subnatid2_prev"], "reason": "a wrong join"})
        self.assertIn("submit_join refused the join", answer)
        self.assertIn("m:m", answer)
        self.assertEqual(["cwd"],
                         session.joins[lf.THA_CROSSWALK]["master_columns"])
        self.assertEqual(["subnatid2"],
                         session.joins[lf.THA_CROSSWALK]["columns"])
        link = {"left_dataset": lf.THA_MASTER_FILE, "left_key": ["cwd"],
                "right_dataset": lf.THA_CROSSWALK,
                "right_key": ["subnatid2_prev"], "expected_cardinality": "",
                "evidence": "", "status": "unsafe_many_to_many",
                "reason": "neither side is unique on the key, so the join "
                          "would be m:m and would invent rows",
                "measured": {}}
        classification = self.built["classification"]
        records = dc.collect_facts(self.built["stata"])
        keys = json.loads(json.dumps(result["keys"]))
        for record in keys:
            if record["dataset"] == lf.THA_CROSSWALK:
                record["join"] = None
        plan = assembly.build_plan(classification, keys, records,
                                   self.reader, links=[link])
        self.assertEqual([], plan["steps"])
        self.assertEqual([lf.THA_CROSSWALK],
                         [g["dataset"] for g in plan["no_join"]])
        found = key_tools.measure_link(self.reader, lf.THA_MASTER_FILE,
                                       ["cwd"], lf.THA_CROSSWALK,
                                       ["subnatid2_prev"])
        for record in keys:
            if record["dataset"] == lf.THA_CROSSWALK:
                record["join"] = {
                    "from_dataset": lf.THA_MASTER_FILE,
                    "master_side": [lf.THA_MASTER_FILE],
                    "master_columns": ["cwd"],
                    "columns": ["subnatid2_prev"],
                    "cardinality": found["cardinality"],
                    "measured": key_agent._join_counts(found),
                    "reason": "a forged record", "flags": []}
        plan = assembly.build_plan(classification, keys, records,
                                   self.reader)
        self.assertEqual([], plan["steps"])
        self.assertEqual([[lf.THA_CROSSWALK, "join_does_not_fit"]],
                         [[g["dataset"], g["status"]]
                          for g in plan["no_join"]])
        self.assertIn("m:m", plan["no_join"][0]["reason"])

    def test_the_count_walk_refuses_an_m_to_m_step_with_two_names(self):
        """CHANGED. This was test_the_run_stops_an_m_to_m_step_with_two_
        names, which ran the pandas run. The prep chat checks a changed
        plan with counts only now, and the same step is m:m there."""
        plan = {"master": lf.THA_MASTER_FILE, "append_key": [],
                "master_key": ["ea", "hhno", "mem_no"],
                "steps": [{"n": 1, "operation": "merge",
                           "input": lf.THA_CROSSWALK, "key": ["cwd"],
                           "left_key": ["cwd"],
                           "right_key": ["subnatid2_prev"],
                           "expected": "m:1", "fixes": [],
                           "columns_in_both": []}]}
        measured = assembly.measure_plan(plan, self.reader)
        self.assertEqual([lf.THA_CROSSWALK],
                         [step["input"] for step in measured["m_to_m"]])
        self.assertIn("m:m", measured["m_to_m"][0]["error"])

    def test_the_prep_chat_refuses_it_before_it_asks(self):
        import prep_tools  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), lf.build_tha, lf.tha_stata_dir,
                             lf.THA_ANSWER)
            chat = prep_tools.PrepTools(built["survey"],
                                        metadata_dir=built["out"])
            with contextlib.redirect_stdout(io.StringIO()):
                dropped = chat.set_assembly_step("drop", lf.THA_CROSSWALK,
                                                 confirm=Keyboard("yes"))
            self.assertIn("changed:", dropped)
            keyboard = Keyboard("yes")
            with contextlib.redirect_stdout(io.StringIO()):
                answer = chat.set_assembly_step(
                    "restore", lf.THA_CROSSWALK, key=["cwd"],
                    using_key=["subnatid2_prev"], confirm=keyboard)
            self.assertIn("m:m", answer)
            self.assertEqual([], keyboard.prompts)
            measured = json.loads(chat.measure_link(
                lf.THA_MASTER_FILE, ["cwd"], lf.THA_CROSSWALK,
                ["subnatid2_prev"]))
            self.assertEqual("m:m", measured["cardinality"])
            self.assertIn("never makes it", measured["refused"])


# ---------------------------------------------------------------------------
# point 9 (9): the same-name joins are unchanged
# ---------------------------------------------------------------------------


def old_fingerprint(plan: dict) -> str:
    """The plan fingerprint exactly as the old commit computed it."""
    import hashlib  # noqa: PLC0415

    shape = {
        "master": plan.get("master") or "",
        "master_key": list(plan.get("master_key") or []),
        "append_key": list(plan.get("append_key") or []),
        "steps": [
            {"n": step.get("n"), "operation": step.get("operation"),
             "input": step.get("input"), "key": list(step.get("key") or []),
             "expected": step.get("expected"),
             "fixes": [{"column": fix.get("column"),
                        "width": fix.get("width"),
                        "type_mismatch": fix.get("type_mismatch"),
                        "leading_zero_mismatch": fix.get(
                            "leading_zero_mismatch")}
                       for fix in step.get("fixes") or []],
             "columns_not_filled": [left.get("column") for left
                                    in step.get("columns_not_filled") or []]}
            for step in plan.get("steps") or []],
        "left_out": sorted(str(gone.get("dataset"))
                           for gone in plan.get("left_out") or []),
    }
    text = json.dumps(shape, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prep_tools_plan(result: dict) -> dict:
    import prep_tools  # noqa: PLC0415

    return prep_tools.plan_of(result)


class TestTheSameNameJoinsAreUnchanged(unittest.TestCase):
    """Point 9 (9). The household and person joins on the same names give
    the same plan, the same run, the same do-file commands and the same
    fingerprint as before, and each step now states its two keys."""

    def run_fixture(self, builder, folder, answer):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return assemble(Path(tmp.name), builder,
                        lambda s: s / folder / "Data" / "Stata", answer)

    def test_the_four_dataset_survey(self):
        built = self.run_fixture(assembly_fixtures.build,
                                 assembly_fixtures.MASTER_FOLDER,
                                 assembly_fixtures.CLASSIFICATION_ANSWER)
        result = built["result"]
        self.assertEqual(
            [("append", "persons_feb.dta", ["hhid", "pid", "month"],
              "rows add"),
             ("merge", "hh.dta", ["hhid"], "m:1"),
             ("merge", "educ.dta", ["hhid", "pid", "month"], "1:1")],
            [(s["operation"], s["input"], s["key"], s["expected"])
             for s in result["steps"]])
        for step in result["steps"]:
            self.assertEqual(step["key"], step["left_key"])
            self.assertEqual(step["key"], step["right_key"])
            self.assertEqual([], step.get("using_columns_dropped") or [])
            self.assertNotIn("link", step)
        text = Path(result["do_file"]).read_text()
        self.assertNotIn("rename", text)
        # CHANGED (2026-09-19): path_in_stata, where it was `raw'.
        self.assertIn('merge m:1 hhid using "`path_in_stata\'/hh.dta"', text)
        import prep_tools  # noqa: PLC0415

        plan = prep_tools.plan_of(result)
        self.assertEqual(old_fingerprint(plan), prep_tools.fingerprint(plan))
        # CHANGED. Two assertions went. The 300 rows were read from the
        # pandas run; test_assembly.TestTheFourDatasetsInStata reads them
        # from the dataset Stata saves. The one note was the unmatched
        # rows of hh.dta, a count of the pandas run; that count stands
        # in the _merge==1 cell after a Stata run, so this plan, which
        # Stata did not run, carries no note.
        self.assertEqual(0, len(result["notes"]))

    def test_the_three_levels(self):
        built = self.run_fixture(
            assembly_fixtures.build_household_person_job,
            "HPJ_2026_LFS_V01_M",
            assembly_fixtures.HOUSEHOLD_PERSON_JOB_ANSWER)
        result = built["result"]
        self.assertEqual([("persons.dta", ["hhid"], "1:m"),
                          ("jobs.dta", ["hhid", "pid"], "1:m")],
                         [(s["input"], s["key"], s["expected"])
                          for s in result["steps"]])
        # CHANGED. The 60 rows were read from the pandas run. The
        # count walk of the prep chat now agrees with the plan, and
        # test_assembly.TestThreeLevelsInOnePlan reads the 60 rows from
        # the dataset Stata saves.
        measured = assembly.measure_plan(prep_tools_plan(result),
                                         built["reader"], result["keys"])
        self.assertEqual([], measured["m_to_m"])
        self.assertEqual([], measured["changed_expectations"])
        for step in result["steps"]:
            self.assertEqual(step["key"], step["right_key"])
        self.assertEqual("", result["review_reason"])


# ---------------------------------------------------------------------------
# the fixture the logic was not written against
# ---------------------------------------------------------------------------


class TestTheLogicIsGeneral(unittest.TestCase):
    """The orchestrator's anti-overfit check. Other names, other money
    and another geography level, with no change to the code."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_alt,
                             lf.alt_stata_dir, lf.ALT_ANSWER,
                             stata="real" if STATA else None,
                             keeps=("1 3",))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_pay_and_rent_are_refused_as_keys(self):
        session = self.built["session"]
        for column in ("pay", "hh_rent"):
            for purpose in kc.PURPOSES:
                with self.subTest(column=column, purpose=purpose):
                    found = session.decide(lf.ALT_PERSONS, column, purpose)
                    self.assertFalse(found.allowed)
            self.assertNotIn(column, session.allowed_names(lf.ALT_PERSONS))

    def test_the_values_of_pay_refuse_it_whatever_it_is_called(self):
        """The name pay is refused by its word already. Its values refuse
        it on their own too: under an identifier's name it stays out."""
        profile = self.built["reader"].profile(lf.ALT_PERSONS, "pay")
        self.assertIn("fractional part", kc.column_refusal(profile))
        found = kc.decide("hh_serial", "Household serial number",
                          profile=profile)
        self.assertFalse(found.allowed)

    def test_the_province_code_joins_the_lookup_m1(self):
        step = step_of(self.result, lf.ALT_LOOKUP)
        self.assertEqual(["prov_code"], step["left_key"])
        self.assertEqual(["subnatid1"], step["right_key"])
        self.assertEqual("m:1", step["expected"])
        self.assertIn("gen subnatid1 = prov_code", step["link"]["evidence"])
        text = Path(self.result["do_file"]).read_text()
        self.assertIn("rename subnatid1 prov_code", commands(text))

    @needs_stata
    def test_stata_matches_every_person_to_the_province(self):
        """CHANGED. The matched rows were read from the pandas run inside
        the test above. Stata counts them now, and the m:1 merge runs
        without r(459), so the cardinality held."""
        counts = counts_of(self.result, lf.ALT_LOOKUP)
        self.assertEqual(len(lf.alt_persons_frame()), counts["merge3"])
        self.assertEqual("assembled", self.result["status"])

    def test_without_the_do_file_line_the_model_joins_by_meaning(self):
        """CHANGED (2026-09-19, the key agent decides each merge). This was
        test_without_the_do_file_line_nothing_is_joined: without a
        do-file line no rule could pair prov_code with subnatid1, and the
        lookup was left out with needs_mapping_evidence. The model now
        decides the join by meaning, and the code measures it. The
        scripted agent pairs the two geography columns of its universes,
        and the measurement accepts prov_code = subnatid1 as m:1. The
        evidence is the model's reason, not a do-file line, and the code's
        own link still says it found no evidence."""
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp),
                             lambda r: lf.build_alt(r, do_file=False),
                             lf.alt_stata_dir, lf.ALT_ANSWER)
        result = built["result"]
        self.assertEqual([], result["no_join"])
        step = step_of(result, lf.ALT_LOOKUP)
        self.assertEqual(["prov_code"], step["left_key"])
        self.assertEqual(["subnatid1"], step["right_key"])
        self.assertEqual("m:1", step["expected"])
        self.assertIn("the key agent's reason", step["link"]["evidence"])
        self.assertNotIn("do-file", step["link"]["evidence"])
        link = next(l for l in result["links"]
                    if l["right_dataset"] == lf.ALT_LOOKUP)
        self.assertEqual("needs_mapping_evidence", link["status"])

    def test_a_documented_link_whose_values_never_meet_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            def build(root):
                survey = lf.build_alt(root)
                frame = lf.alt_lookup_frame()
                frame["subnatid1"] = frame["subnatid1"] + 100
                write_dta(lf.alt_stata_dir(survey) / lf.ALT_LOOKUP, frame)
                return survey

            built = assemble(Path(tmp), build, lf.alt_stata_dir,
                             lf.ALT_ANSWER)
        # CHANGED (2026-09-19, every U dataset needs a join). The lookup
        # was left out with no_value_overlap. submit_join refuses the join
        # with no_value_overlap now, and the plan names the lookup in
        # no_join with that attempt.
        gone = built["result"]["no_join"][0]
        self.assertEqual("no_join", gone["status"])
        self.assertEqual({"no_value_overlap"},
                         {a["status"] for a in gone["attempts"]})
        self.assertEqual([], built["result"]["steps"])

    def test_the_decision_code_names_no_local_term(self):
        """A test that fails when a survey's own word enters the rule."""
        local_words = ("cwd", "changwad", "changwat", "baht", "bahts",
                       "living quart", "amphoe", "amphur", "tambon",
                       "lfs461", "thailand", "prov_code", "hh_rent",
                       "pesos", "rupees")
        files = ("key_columns.py", "key_tools.py", "key_agent.py",
                 "link_evidence.py", "assembly.py", "prep_tools.py")
        for name in files:
            text = (ASSEMBLY_DIR / name).read_text(encoding="utf-8").lower()
            for word in local_words:
                with self.subTest(file=name, word=word):
                    self.assertIsNone(
                        re.search(rf"(?<![a-z0-9_]){re.escape(word)}"
                                  rf"(?![a-z0-9_])", text),
                        f"{name} names the local term {word!r}")

    def test_the_currency_list_is_a_general_list(self):
        names = kc.currency_names()
        self.assertGreaterEqual(len(names), 80)
        for general in ("euro", "dollar", "rupee", "peso", "naira", "yen",
                        "franc", "shilling", "dinar", "pound"):
            self.assertIn(general, names)


# ---------------------------------------------------------------------------
# point 3: documented local identifiers, read from the survey's do-files
# ---------------------------------------------------------------------------


class TestTheDoFileEvidence(unittest.TestCase):
    """Point 3. A local code is linked only through documented evidence.
    The do-files are read, never written, inside the survey folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.survey = self.root / "ABC_2020_LFS"
        self.programs = self.survey / "ABC_2020_LFS_V01_M_V01_A_GLD" \
            / "Programs"
        self.programs.mkdir(parents=True)

    def test_the_mapping_forms_are_read(self):
        (self.programs / "harm.do").write_text(
            "* a comment: gen subnatid9 = nothing\n"
            "gen subnatid1 = prov\n"
            "generate double subnatid2 = real(dist)\n"
            "clonevar hhid = hh_serial\n"
            "rename memno pid\n"
            "destring psu_txt, gen(psu) force\n"
            "gen byte urban = 1 if area == 2\n"
            "gen year = 2020\n"
            "/* gen subnatid3 = hidden */\n"
            "replace subnatid1 = prov2 // a note\n")
        found = link_evidence.mappings(self.survey)
        pairs = [(m["source"], m["target"], m["line"]) for m in found]
        self.assertEqual([("prov", "subnatid1", 2), ("dist", "subnatid2", 3),
                          ("hh_serial", "hhid", 4), ("memno", "pid", 5),
                          ("psu_txt", "psu", 6), ("prov2", "subnatid1", 10)],
                         pairs)
        self.assertEqual("gen subnatid1 = prov", found[0]["statement"])
        self.assertTrue(found[0]["file"].endswith("Programs/harm.do"))

    def test_a_statement_is_rebuilt_from_names_and_holds_no_value(self):
        (self.programs / "harm.do").write_text(
            f"gen subnatid1 = prov\nreplace x = {lf.SENTINEL_NUMBER} if y\n")
        text = json.dumps(link_evidence.mappings(self.survey))
        self.assertNotIn(str(lf.SENTINEL_NUMBER), text)

    def test_nothing_outside_the_survey_folder_is_read(self):
        outside = self.root / "elsewhere"
        outside.mkdir()
        (outside / "other.do").write_text("gen subnatid1 = leaked\n")
        link = self.programs / "linked.do"
        try:
            os.symlink(outside / "other.do", link)
        except OSError:
            self.skipTest("this file system refuses a symbolic link")
        self.assertEqual([], link_evidence.mappings(self.survey))

    def test_the_partners_run_both_ways(self):
        (self.programs / "harm.do").write_text("gen subnatid2 = cwd\n")
        partners = link_evidence.partners(link_evidence.mappings(self.survey))
        self.assertEqual("subnatid2", partners["cwd"][0]["partner"])
        self.assertEqual("cwd", partners["subnatid2"][0]["partner"])

    def test_a_documented_local_code_takes_its_partners_concept(self):
        """CHANGED. At 1b1a186 the evidence was the only thing that let
        cwd in: without it the rule refused cwd. Now the model puts cwd in
        the universe as geography, and no veto stops it. The evidence
        still does its job: it names the level, which the link needs."""
        documented = [{"partner": "subnatid2",
                       "evidence": "gen subnatid2 = cwd in x.do, line 1"}]
        plain = kc.decide("cwd", "changwad", kc.JOIN_KEY,
                          role=kc.GEOGRAPHY)
        self.assertTrue(plain.allowed)
        self.assertEqual("geography", plain.concept)
        found = kc.decide("cwd", "changwad", kc.JOIN_KEY,
                          documented=documented, role=kc.GEOGRAPHY)
        self.assertTrue(found.allowed, found.reason)
        self.assertEqual("geography_level_2", found.concept)
        self.assertIn("x.do", found.evidence)

    def test_a_document_never_turns_a_characteristic_into_a_key(self):
        """CHANGED. ``b7`` with the partner ``age`` was refused because no
        word list explained b7. No veto names b7, so it passes the vetoes.
        The document still adds nothing to it: no concept and no
        evidence. The two money columns stay refused.

        CHANGED (2026-09-18, flags). The two money columns are allowed
        now, and each carries the money flag, which a link carries to the
        person."""
        found = kc.decide("b7", "", kc.JOIN_KEY,
                          documented=[{"partner": "age"}])
        self.assertTrue(found.allowed)
        self.assertEqual(("", ""), (found.concept, found.evidence))
        for name, label, partner in (("wage_m", "Monthly wage", "subnatid1"),
                                     ("amt", "Amount paid", "hhid")):
            with self.subTest(name=name):
                found = kc.decide(name, label, kc.JOIN_KEY,
                                  documented=[{"partner": partner}],
                                  role=kc.GEOGRAPHY)
                self.assertTrue(found.allowed)
                self.assertEqual([kc.MONEY_FLAG],
                                 [f.kind for f in found.flags])


# ---------------------------------------------------------------------------
# point 8: the structural classifications
# ---------------------------------------------------------------------------


class TestTheStructuralClassifications(unittest.TestCase):
    """Point 8. The vocabulary names lookup, crosswalk and aggregate
    tables. The classification is evidence, and the data still decides."""

    def test_the_words_are_in_the_vocabulary(self):
        vocabulary = dc.load_vocabulary()
        for word in ("lookup", "crosswalk", "geography-lookup",
                     "industry-lookup", "occupation-lookup",
                     "education-lookup", "aggregate"):
            with self.subTest(word=word):
                self.assertEqual("structures",
                                 dc.word_kind(word, vocabulary))
                self.assertEqual([], dc.check_classification(
                    word, vocabulary)["unknown"])

    def test_the_prompt_names_them(self):
        prompt = dc.load_prompt()
        for word in ("crosswalk", "geography-lookup", "aggregate"):
            self.assertIn(word, prompt)

    def test_the_roles_come_from_the_classification(self):
        classification = {"rows": [
            {"dataset": "a.dta", "classification": "crosswalk"},
            {"dataset": "b.dta", "classification": "geography-lookup"},
            {"dataset": "c.dta", "classification": "labor over-15"},
            {"dataset": "d.dta", "classification": "aggregate"}]}
        self.assertEqual({"a.dta": kc.CROSSWALK,
                          "b.dta": kc.GEOGRAPHY_LOOKUP,
                          "c.dta": kc.OBSERVATIONAL,
                          "d.dta": kc.AGGREGATE},
                         key_agent.dataset_roles(classification))

    def test_a_table_is_never_the_master_while_a_survey_file_exists(self):
        entries = [
            {"file": "codes.dta", "rows": 900, "facts": {},
             "module_words": (), "subset_words": (), "period_word": "",
             "structure_words": ("industry-lookup",)},
            {"file": "persons.dta", "rows": 120, "facts": {},
             "module_words": ("labor",), "subset_words": (),
             "period_word": "", "structure_words": ()}]
        master, reason = dc.choose_master(entries)
        self.assertEqual("persons.dta", master)
        self.assertIn("survey file", reason)

    def test_a_lookup_that_repeats_its_code_is_not_joined(self):
        """The classification says industry lookup, and the data says the
        code repeats. The data wins: no unique key, no join."""
        with tempfile.TemporaryDirectory() as tmp:
            def build(root):
                survey = lf.build_industry(root)
                frame = pd.concat([lf.ind_lookup_frame()] * 2)
                write_dta(lf.ind_stata_dir(survey) / lf.IND_LOOKUP, frame,
                          {"isic4": "ISIC code",
                           "broad_sector": "Broad sector group"})
                return survey

            built = assemble(Path(tmp), build, lf.ind_stata_dir,
                             lf.IND_ANSWER)
        result = built["result"]
        # CHANGED (2026-09-19, every U dataset needs a join). The lookup
        # was left out with its key status. The join the key agent
        # submits repeats the code on both sides, so submit_join refuses
        # it as m:m, and the plan names the lookup in no_join.
        record = next(k for k in result["keys"]
                      if k["dataset"] == lf.IND_LOOKUP)
        self.assertEqual("candidates_measured_not_unique", record["status"])
        # CHANGED (2026-10-29, the code drops exact copies). The test
        # asserted no step and the lookup in no_join with an m:m attempt.
        # Every repeated row of this lookup is an exact copy of another
        # row. The code now drops the copies with no model call, so the
        # code is unique after the rule and the lookup joins m:1. The key
        # record above still says that the code repeats in the file.
        self.assertEqual([], result["no_join"])
        self.assertEqual([(lf.IND_LOOKUP, "m:1")],
                         [(step["input"], step["expected"])
                          for step in result["steps"]])
        entry = next(e for e in result["duplicate_rules"]
                     if e["dataset"] == lf.IND_LOOKUP)
        self.assertEqual(([{"rule": "drop_exact"}], True, 0),
                         (entry["rules"], entry["by_code"],
                          entry["duplicates_after"]))


# ---------------------------------------------------------------------------
# point 4: the prep chat's tools
# ---------------------------------------------------------------------------


class TestThePrepChatTools(unittest.TestCase):
    """Point 4. The chat measures a link and compares a column under two
    names, with the same rule the step uses. The plan it reads carries
    the link, its evidence and every status."""

    @classmethod
    def setUpClass(cls):
        import prep_tools  # noqa: PLC0415
        import readiness_chat as rc  # noqa: PLC0415

        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_tha,
                             lf.tha_stata_dir, lf.THA_ANSWER)
        cls.chat = prep_tools.PrepTools(cls.built["survey"],
                                        metadata_dir=cls.built["out"])
        _, dispatch = rc.build_tools(cls.built["out"], None,
                                     survey_root=cls.built["survey"],
                                     stage="prep")
        # A plain function, so the class does not bind it as a method.
        cls.dispatch = staticmethod(dispatch)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_measure_link_is_a_free_prep_tool(self):
        answer = json.loads(self.dispatch("measure_link", {
            "file_a": lf.THA_MASTER_FILE, "columns_a": ["cwd"],
            "file_b": lf.THA_CROSSWALK, "columns_b": ["subnatid2"]}))
        self.assertEqual("m:1", answer["cardinality"])
        self.assertEqual(76, answer["distinct_shared"])

    def test_measure_link_refuses_a_decimal_and_measures_a_flag(self):
        """CHANGED (2026-09-18, flags). Was
        test_measure_link_refuses_a_characteristic, on baht. baht holds
        whole numbers, and its money words are a flag, so the chat
        measures it and returns counts only: the sentinel in baht's data
        stays out. The refusal is asserted on weight, whose decimal values
        the measured block stops."""
        answer = self.dispatch("measure_link", {
            "file_a": lf.THA_MASTER_FILE, "columns_a": ["weight"],
            "file_b": lf.THA_CROSSWALK, "columns_b": ["subnatid2"]})
        self.assertIn("weight is refused", answer)
        self.assertNotIn('"cardinality"', answer)
        answer = self.dispatch("measure_link", {
            "file_a": lf.THA_MASTER_FILE, "columns_a": ["baht"],
            "file_b": lf.THA_CROSSWALK, "columns_b": ["subnatid2"]})
        self.assertIn('"cardinality"', answer)
        self.assertNotIn(str(lf.SENTINEL_NUMBER), answer)

    def test_compare_columns_takes_column_b(self):
        answer = json.loads(self.dispatch("compare_columns", {
            "file_a": lf.THA_MASTER_FILE, "file_b": lf.THA_CROSSWALK,
            "column": "cwd", "column_b": "subnatid2"}))
        self.assertEqual("subnatid2", answer["column_b"])

    def test_the_plan_shows_the_link_and_the_statuses(self):
        blob = json.loads(self.chat.read_assembly_plan().split("\n", 1)[1]
                          .rsplit("\n", 1)[0])
        step = step_of(blob, lf.THA_CROSSWALK)
        self.assertEqual(["cwd"], step["left_key"])
        self.assertEqual(["subnatid2"], step["right_key"])
        self.assertIn("gen subnatid2 = cwd", step["link_evidence"])
        statuses = {k["dataset"]: k["status"] for k in blob["keys"]}
        self.assertEqual("unique_primary_key_found",
                         statuses[lf.THA_CROSSWALK])
        self.assertEqual("join_key_names_differ", blob["links"][0]["status"])
        master = next(k for k in blob["keys"]
                      if k["dataset"] == lf.THA_MASTER_FILE)
        self.assertEqual(["ea", "hhno", "mem_no"], master["primary_key"])

    def test_describe_datasets_names_the_join_key_concepts(self):
        described = json.loads(self.chat.describe_datasets(lf.THA_CROSSWALK))
        columns = {c["column"]: c for c in described[0]["columns_shown"]}
        self.assertEqual("crosswalk", described[0]["dataset_role"])
        self.assertTrue(columns["subnatid2"]["a_join_key_may_use_it"])
        self.assertEqual("geography_level_2", columns["subnatid2"]["concept"])

    def test_the_using_key_must_pair_with_the_key(self):
        with contextlib.redirect_stdout(io.StringIO()):
            answer = self.chat.set_assembly_step(
                "set_key", lf.THA_CROSSWALK, key=["cwd", "reg"],
                using_key=["subnatid2"], confirm=Keyboard("yes"))
        self.assertIn("same number of columns", answer)


class TestThePrepChatWithoutEvidence(unittest.TestCase):
    """Point 4 and point 3. Without the do-file line nothing names the
    level of cwd. The plan says the crosswalk needs mapping evidence.

    CHANGED. At 1b1a186 the chat also refused cwd as a join column,
    because no word list explained it. No hard veto names a province
    code, so a person may now join on it: the chat measures the join and
    asks before it writes. The test that proves it builds its own survey,
    because the join it makes changes the plan the class shares.

    CHANGED (2026-09-19, the key agent decides each merge). The model
    now joins the crosswalk by meaning even without the do-file line. To
    keep a plan the chat must complete, the scripted agent here submits
    no join (``join=False``): the crosswalk has no join, and the plan is
    incomplete. The chat then sets the join with set_assembly_step
    restore, and the plan is complete."""

    @staticmethod
    def no_join(session):
        return fakes.GreedySearch(session, join=False)

    @classmethod
    def setUpClass(cls):
        import prep_tools  # noqa: PLC0415

        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name),
                             lambda r: lf.build_tha(r, do_file=False),
                             lf.tha_stata_dir, lf.THA_ANSWER,
                             runner=cls.no_join)
        cls.chat = prep_tools.PrepTools(cls.built["survey"],
                                        metadata_dir=cls.built["out"])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_plan_says_the_crosswalk_has_no_join(self):
        """CHANGED (2026-09-19). The crosswalk was in left_out with
        needs_mapping_evidence. It is in no_join now, and the plan says it
        is incomplete. The code's link still says what it found."""
        blob = json.loads(self.chat.read_assembly_plan().split("\n", 1)[1]
                          .rsplit("\n", 1)[0])
        self.assertEqual([], blob["steps"])
        self.assertEqual([], blob["left_out"])
        # CHANGED (2026-10-30, datasets left out with no join). The view
        # said incomplete: true. The crosswalk is left out with no join,
        # and the view no longer calls the plan incomplete for it.
        self.assertNotIn("incomplete", blob)
        self.assertEqual([[lf.THA_CROSSWALK, "no_join"]],
                         [[g["dataset"], g["status"]]
                          for g in blob["no_join"]])
        self.assertEqual("needs_mapping_evidence", blob["links"][0]["status"])
        statuses = {k["dataset"]: k["status"] for k in blob["keys"]}
        self.assertEqual("unique_primary_key_found",
                         statuses[lf.THA_CROSSWALK])

    def test_a_person_may_join_on_an_unexplained_column(self):
        """CHANGED. The test asserted "cwd is refused" and no question.
        Now the chat measures the join (m:1), asks the person, and joins
        on the typed yes. A column a veto stops is still refused.

        CHANGED (2026-09-18, flags). The refused column was baht, whose
        money words are a flag now. It is weight, whose decimal values the
        measured block stops."""
        import prep_tools  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp),
                             lambda r: lf.build_tha(r, do_file=False),
                             lf.tha_stata_dir, lf.THA_ANSWER,
                             runner=self.no_join)
            chat = prep_tools.PrepTools(built["survey"],
                                        metadata_dir=built["out"])
            keyboard = Keyboard("yes")
            with contextlib.redirect_stdout(io.StringIO()):
                answer = chat.set_assembly_step(
                    "restore", lf.THA_CROSSWALK, key=["cwd"],
                    using_key=["subnatid2"], confirm=keyboard)
                money = chat.set_assembly_step(
                    "restore", lf.THA_CROSSWALK, key=["weight"],
                    using_key=["subnatid2"], confirm=Keyboard("yes"))
            blob = json.loads((built["out"]
                               / assembly.JSON_NAME).read_text())
        self.assertIn("changed:", answer)
        self.assertIn("cwd = subnatid2", answer)
        self.assertEqual(1, len(keyboard.prompts))
        self.assertIn("weight is refused", money)
        # New at 2026-09-19: the join completes the plan.
        self.assertEqual([], blob["no_join"])
        self.assertEqual("planned", blob["status"])
        step = blob["steps"][0]
        self.assertEqual(["cwd"], step["join"]["master_columns"])
        self.assertEqual("m:1", step["join"]["cardinality"])


class TestThePrepChatChangesATwoNameStep(unittest.TestCase):
    """Point 4. A person drops the crosswalk and puts it back on two
    names. The plan, the do-file, the keep rule and the Stata run follow,
    and the fingerprints agree."""

    def test_a_person_restores_the_crosswalk_on_two_names(self):
        """CHANGED. The flow ran run_assembly, the pandas run, and read
        "1140 matched" and an assembled_fingerprint from it. The flow now
        writes assembly.do, sets the keep rule, and runs assembly.do in
        Stata; the matched rows are Stata's _merge == 3 count, and the
        final run carries the plan's fingerprint. Real Stata runs when it
        is installed, the fake otherwise.

        CHANGED (the flow, not an assertion). A check run now comes before
        set_merge_keep. A keep rule typed before Stata counted its step
        no longer reaches a save, so the old flow ended in a check run.
        The person now sees Stata's counts first, as the owner's order
        asks, and every assertion below is the same."""
        import prep_tools  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        built = assemble(Path(tmp.name), lf.build_tha, lf.tha_stata_dir,
                         lf.THA_ANSWER)
        out = built["out"]
        rows = len(lf.tha_survey_frame())
        exe = STATA or str(stata_fakes.fake_exe(
            Path(tmp.name) / "fake", {"counts": {"1": {
                "MERGE1": 0, "MERGE2": 1, "MERGE3": rows, "ROWS": rows + 1,
                "KEPT": rows}}, "master_rows": rows, "final": [rows, 12]}))
        chat = prep_tools.PrepTools(built["survey"], metadata_dir=out)
        with contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value=exe):
            dropped = chat.set_assembly_step("drop", lf.THA_CROSSWALK,
                                             confirm=Keyboard("yes"))
            changed = chat.set_assembly_step(
                "restore", lf.THA_CROSSWALK, key=["cwd"],
                using_key=["subnatid2"], confirm=Keyboard("yes"))
            wrote = chat.write_assembly_do(confirm=Keyboard("yes"))
            checked = chat.run_assembly_do(confirm=Keyboard("yes"))
            kept = chat.set_merge_keep(1, "1 3", confirm=Keyboard("yes"))
            ran = chat.run_assembly_do(confirm=Keyboard("yes"))
        self.assertIn("(check run)", checked)
        self.assertIn("changed:", dropped)
        self.assertIn("changed:", changed)
        self.assertIn("cwd = subnatid2", changed)
        self.assertIn("written", wrote)
        self.assertIn("set: step 1 keeps 1 3", kept)
        self.assertIn(f"_merge == 3: {rows}", ran)
        blob = json.loads((out / assembly.JSON_NAME).read_text())
        step = step_of(blob, lf.THA_CROSSWALK)
        self.assertEqual(["subnatid2"], step["right_key"])
        stamp = blob["prep_chat"]
        plan_print = prep_tools.fingerprint(prep_tools.plan_of(blob))
        self.assertEqual(plan_print, stamp["do_file_fingerprint"])
        self.assertEqual(plan_print,
                         blob["stata"]["final_run"]["plan_fingerprint"])
        self.assertEqual("assembled", blob["status"])
        text = (out / assembly.DO_NAME).read_text()
        self.assertIn("rename subnatid2 cwd", commands(text))
        self.assertIn("keep if inlist(_merge, 1, 3)", commands(text))


# ---------------------------------------------------------------------------
# point 2 and point 9 (4), (5) on the GLD labels: a job word is the
# context of an industry or an occupation code
# ---------------------------------------------------------------------------

# The GLD labels name an industry or an occupation code through the job.
# (name, label, the lookup role of its kind, the role it holds).
JOB_LABELLED_CODES = (
    ("industrycat_isic", "ISIC code of primary job 7 day recall",
     kc.INDUSTRY_LOOKUP, kc.INDUSTRY_CODE),
    ("occup_isco", "ISCO code of primary job 7 day recall",
     kc.OCCUPATION_LOOKUP, kc.OCCUPATION_CODE),
    ("ind_main", "Industry of main job", kc.INDUSTRY_LOOKUP,
     kc.INDUSTRY_CODE),
    ("occ_main", "Occupation in main job (ISCO-08)", kc.OCCUPATION_LOOKUP,
     kc.OCCUPATION_CODE),
    ("isic4", "ISIC Rev.4 class of economic activity", kc.INDUSTRY_LOOKUP,
     kc.INDUSTRY_CODE),
    # The same label under a name that says nothing, so the label alone
    # must carry the code past its job word.
    ("class4", "ISIC Rev.4 class of economic activity", kc.INDUSTRY_LOOKUP,
     kc.INDUSTRY_CODE),
    ("q12", "Branch of economic activity", kc.INDUSTRY_LOOKUP,
     kc.INDUSTRY_CODE),
)

# Columns about the employment itself. A job word is not the only thing
# their labels say: "hours", "worked", "wage", "employment status" and
# "type of employment" describe the work, and they stay refusals. The
# labels of relab, i05 and natem come from survey files on this machine,
# where a first draft of this fix read them as occupation codes.
EMPLOYMENT_ITSELF = (
    ("whours", "Hours worked in the industry"),
    ("q20", "Employment status in main job"),
    ("q21", "Wage in the industry of the main job"),
    ("relab", "Type of employment in main occupation"),
    ("i05", "What was the employment status in the last occupation?"),
    ("natem", "C17-Nature of Employment (Primary Occupation)"),
    # The employment NAME patterns stay: a column named activity is
    # refused whatever its label says.
    ("activity", "Branch of economic activity"),
)


class TestAJobWordIsTheContextOfACode(unittest.TestCase):
    """Point 2 and point 9 (4) and (5), on the labels GLD writes. The job
    words of an industry or an occupation code's label say which job the
    code describes. They do not refuse it as the employment of the
    person. The code still never identifies a person."""

    def test_a_job_labelled_code_joins_a_survey_file(self):
        """CHANGED. The role was the one the domain words read. The
        model gives it now, so the test hands it in, and the concept
        follows it."""
        for name, label, _, role in JOB_LABELLED_CODES:
            with self.subTest(name=name, label=label):
                found = kc.decide(name, label, kc.JOIN_KEY, kc.OBSERVATIONAL,
                                  role=role)
                self.assertTrue(found.allowed, found.reason)
                self.assertEqual(role, found.role)
                self.assertEqual(kc.DOMAIN_OF_ROLE[role], found.concept)

    def test_a_job_labelled_code_keys_its_own_lookup(self):
        """CHANGED. The same change: the role is the model's."""
        for name, label, lookup, role in JOB_LABELLED_CODES:
            with self.subTest(name=name, label=label):
                found = kc.decide(name, label, kc.PRIMARY_KEY, lookup,
                                  role=role)
                self.assertTrue(found.allowed, found.reason)
                self.assertEqual(role, found.role)

    def test_a_job_labelled_code_is_flagged_in_a_survey_file(self):
        """CHANGED (2026-09-18, flags). Was
        test_a_job_labelled_code_never_keys_a_survey_file, which asserted
        a refusal with "never identifies a person". Each code is allowed
        with the domain flag alone: its job words are still read as its
        context, so no employment flag joins it."""
        for name, label, _, _ in JOB_LABELLED_CODES:
            with self.subTest(name=name, label=label):
                found = kc.decide(name, label, kc.PRIMARY_KEY,
                                  kc.OBSERVATIONAL)
                self.assertTrue(found.allowed)
                self.assertEqual([kc.DOMAIN_FLAG],
                                 [f.kind for f in found.flags])
                self.assertIn("rarely identifies a person",
                              kc.flag_text(found))

    def test_the_employment_itself_stays_flagged(self):
        """CHANGED. The test also asked for a refusal in a join key and
        in a lookup's primary key. The owner's veto (a) guards the
        primary key of a survey file, so the test asks there. The wage
        column is refused everywhere, by veto (c).

        CHANGED (2026-09-18, flags). Was
        test_the_employment_itself_stays_refused. Each column carries the
        employment flag (the wage column the money flag) in place of the
        refusal. The old test also asserted that the refusal was not the
        domain rule's, because a veto gave one reason only. A column can
        carry several flags now: "Hours worked in the industry" carries
        the employment flag and the domain flag, so the test asserts that
        the employment flag is there. The wage column carries the money
        flag in every purpose and role."""
        for name, label in EMPLOYMENT_ITSELF:
            with self.subTest(name=name):
                found = kc.decide(name, label, kc.PRIMARY_KEY,
                                  kc.OBSERVATIONAL)
                self.assertTrue(found.allowed)
                self.assertIn(kc.PERSON_FLAG if name != "q21"
                              else kc.MONEY_FLAG,
                              [f.kind for f in found.flags])
        for purpose, role in ((kc.JOIN_KEY, kc.OBSERVATIONAL),
                              (kc.PRIMARY_KEY, kc.INDUSTRY_LOOKUP),
                              (kc.JOIN_KEY, kc.INDUSTRY_LOOKUP)):
            with self.subTest(purpose=purpose, role=role):
                self.assertIn(kc.MONEY_FLAG, [f.kind for f in kc.decide(
                    "q21", "Wage in the industry of the main job", purpose,
                    role).flags])

    def test_an_education_code_reads_no_job_word(self):
        """Education describes the person and not a job. A label that
        joins an education word to a job word is a question about the
        job, so the job word still refuses it."""
        # CHANGED. The purposes were a join key and an education lookup's
        # primary key. Veto (a) guards the primary key of a survey file,
        # so the job word is read there.
        # CHANGED (2026-09-18, flags). The job word gives the employment
        # flag in place of a refusal.
        for name, label in (
                ("belowqua", "Work below your level of qualification"),
                ("outsidequa", "Work outside your training or "
                               "qualification")):
            with self.subTest(name=name):
                found = kc.decide(name, label, kc.PRIMARY_KEY,
                                  kc.OBSERVATIONAL)
                self.assertTrue(found.allowed)
                self.assertIn("employment", kc.flag_text(found))


class TestTheGldJobLabelsJoinTheirLookups(unittest.TestCase):
    """Point 9 (5) end to end, on the labels GLD writes. A person file
    whose industry and occupation codes are labelled by the job joins an
    industry lookup and an occupation lookup, both m:1."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_jobs,
                             lf.job_stata_dir, lf.JOB_ANSWER,
                             stata="real" if STATA else None,
                             keeps=("1 3", "1 3"))
        cls.result = cls.built["result"]
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_both_lookups_join_m1(self):
        self.assertEqual(lf.JOB_PERSONS, self.result["master"])
        self.assertEqual([], self.result["left_out"])
        for lookup, left, right in ((lf.JOB_ISIC, "industrycat_isic",
                                     "class4"),
                                    (lf.JOB_ISCO, "occup_isco", "isco08")):
            with self.subTest(lookup=lookup):
                step = step_of(self.result, lookup)
                self.assertEqual([left], step["left_key"])
                self.assertEqual([right], step["right_key"])
                self.assertEqual("m:1", step["expected"])
                self.assertEqual("join_key_names_differ",
                                 step["link"]["status"])
                self.assertIn("classified as", step["link"]["evidence"])

    @needs_stata
    def test_every_person_row_finds_its_codes(self):
        """CHANGED. The counts were read from the pandas run. Stata's
        counts give the same: every person matched on both lookups, and
        no lookup row is left without a person."""
        persons = len(lf.job_persons_frame())
        for lookup in (lf.JOB_ISIC, lf.JOB_ISCO):
            with self.subTest(lookup=lookup):
                counts = counts_of(self.result, lookup)
                self.assertEqual(persons, counts["merge3"])
                self.assertEqual(0, counts["merge1"])
                self.assertEqual(0, counts["merge2"])
        self.assertEqual(persons,
                         self.result["stata"]["final_run"]["final"]["rows"])

    def test_the_plan_expects_every_person_to_find_its_codes(self):
        """NEW. Without Stata, the plan's own measure_link counts say the
        same, and they are what Stata's counts are compared with."""
        persons = len(lf.job_persons_frame())
        for lookup in (lf.JOB_ISIC, lf.JOB_ISCO):
            with self.subTest(lookup=lookup):
                expected = step_of(self.result, lookup)["expected_counts"]
                self.assertEqual((0, 0, persons),
                                 (expected["merge1"], expected["merge2"],
                                  expected["merge3"]))

    def test_the_lookups_are_keyed_on_their_codes(self):
        records = {k["dataset"]: k for k in self.result["keys"]}
        self.assertEqual(["class4"], records[lf.JOB_ISIC]["key"])
        self.assertEqual("industry", records[lf.JOB_ISIC]["grain"])
        self.assertEqual(["isco08"], records[lf.JOB_ISCO]["key"])
        self.assertEqual("occupation", records[lf.JOB_ISCO]["grain"])
        for name in (lf.JOB_ISIC, lf.JOB_ISCO):
            self.assertEqual("unique_primary_key_found",
                             records[name]["status"])
        self.assertEqual(["hhid", "pid"], records[lf.JOB_PERSONS]["key"])

    def test_hours_worked_is_no_join_candidate(self):
        person = next(k for k in self.result["keys"]
                      if k["dataset"] == lf.JOB_PERSONS)
        columns = [column for candidate in person["link_candidates"]
                   for column in candidate["columns"]]
        self.assertIn("industrycat_isic", columns)
        self.assertIn("occup_isco", columns)
        self.assertNotIn("whours", columns)

    def test_the_text_puts_an_before_a_vowel(self):
        """The checker found "a industry lookup" in the agent's text. The
        do-file, the plan and the agent now read "an industry"."""
        self.assertIn("it is an industry table keyed on class4", self.text)
        self.assertIn("it is an occupation table keyed on isco08",
                      self.text)
        self.assertEqual("an occupation lookup: an occupation code may key "
                         "its rows",
                         kc.role_sentence(kc.OCCUPATION_LOOKUP))
        for wrong in ("a industry", "a occupation", "a education",
                      "a aggregate"):
            with self.subTest(wrong=wrong):
                self.assertNotIn(wrong, self.text)
                for role in kc.LOOKUP_ROLES:
                    self.assertNotIn(wrong, kc.role_sentence(role))

    def test_the_do_file_renames_both_lookup_keys(self):
        lines = commands(self.text)
        for right, left in (("class4", "industrycat_isic"),
                            ("isco08", "occup_isco")):
            with self.subTest(left=left):
                self.assertIn(f"rename {right} {left}", lines)
                self.assertTrue(any(
                    line.startswith(f"merge m:1 {left} using ")
                    for line in lines))


# ---------------------------------------------------------------------------
# point 2 in the prep chat: a domain code never enters a person key
# ---------------------------------------------------------------------------


def plan_on_disk(out: Path) -> dict:
    import prep_tools  # noqa: PLC0415

    return prep_tools.plan_of(json.loads((out / assembly.JSON_NAME)
                                         .read_text()))


class TestThePrepChatLeavesDomainCodesToThePerson(unittest.TestCase):
    """Point 2 in the prep chat. The key of an append identifies the
    rows of the appended master, and the key of a merge identifies the
    rows of its unique side. Both are primary keys, so the chat reads
    them with the primary-key rule in the dataset's role. An education
    code that happens to be unique inside each household is refused as
    a person key. A key of identifiers still changes, and a domain code
    still joins its lookup.

    CHANGED (2026-09-18, flags). The class was
    TestThePrepChatKeepsDomainCodesOutOfPersonKeys. The domain rule is a
    flag now, and the chat asks key_columns, so the chat no longer
    refuses an education code in a person key: it measures the key and
    asks the person, and nothing changes without the typed yes. The
    chat does not show the flag in its question yet; that is a follow-up
    in prep_tools.py, which belongs to another build."""

    def setUp(self):
        import prep_tools  # noqa: PLC0415

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.built = assemble(Path(tmp.name), lf.build_person_files,
                              lf.pf_stata_dir, lf.PF_ANSWER)
        self.out = self.built["out"]
        self.chat = prep_tools.PrepTools(self.built["survey"],
                                         metadata_dir=self.out)
        self.before = plan_on_disk(self.out)
        self.assertEqual("append", step_of(self.before, lf.PF_FEB)
                         ["operation"])
        self.assertEqual("1:1", step_of(self.before, lf.PF_HEALTH)
                         ["expected"])

    def change(self, dataset: str, key: list[str],
               keyboard: Keyboard) -> str:
        with contextlib.redirect_stdout(io.StringIO()):
            return self.chat.set_assembly_step("set_key", dataset, key=key,
                                               confirm=keyboard)

    def test_an_append_key_with_an_education_code_goes_to_the_person(self):
        """CHANGED (2026-09-18, flags). Was
        test_an_append_key_refuses_an_education_code, which asserted a
        refusal and no question. The chat asks the person now, and a "no"
        leaves the plan as it was."""
        keyboard = Keyboard("no")
        answer = self.change(lf.PF_FEB, ["hhid", "educat4", "month"],
                             keyboard)
        self.assertNotIn("educat4 is refused", answer)
        self.assertIn("did not confirm", answer)
        self.assertEqual(1, len(keyboard.prompts))
        after = plan_on_disk(self.out)
        self.assertEqual(["hhid", "pid", "month"], after["append_key"])
        self.assertEqual(self.before, after)

    def test_a_person_merge_key_with_an_education_code_goes_to_the_person(
            self):
        """The counts accept hhid educat4 month: both files are unique
        on it and the join is 1:1. The rule refuses it.

        CHANGED (2026-09-18, flags). Was
        test_a_person_merge_key_refuses_an_education_code. The education
        code is a flag now, so the chat asks the person, and a "no"
        leaves the plan as it was."""
        keyboard = Keyboard("no")
        answer = self.change(lf.PF_HEALTH, ["hhid", "educat4", "month"],
                             keyboard)
        self.assertNotIn("educat4 is refused", answer)
        self.assertIn("did not confirm", answer)
        self.assertEqual(1, len(keyboard.prompts))
        self.assertEqual(self.before, plan_on_disk(self.out))

    def test_a_key_of_identifiers_still_changes(self):
        """The same two steps take a key of identifiers. The check does
        not block correct work."""
        for dataset in (lf.PF_FEB, lf.PF_HEALTH):
            with self.subTest(dataset=dataset):
                keyboard = Keyboard("yes")
                answer = self.change(dataset, ["month", "hhid", "pid"],
                                     keyboard)
                self.assertIn("changed:", answer)
                self.assertEqual(1, len(keyboard.prompts))
                self.assertEqual(["month", "hhid", "pid"],
                                 step_of(plan_on_disk(self.out), dataset)
                                 ["key"])

    def test_a_domain_code_still_joins_its_lookup(self):
        """A person drops the industry lookup, puts it back on the job-
        labelled industry code, and sets the occupation lookup's key. The
        primary-key rule reads the lookup side in its role, so both
        pass."""
        import prep_tools  # noqa: PLC0415

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        built = assemble(Path(tmp.name), lf.build_jobs, lf.job_stata_dir,
                         lf.JOB_ANSWER)
        chat = prep_tools.PrepTools(built["survey"],
                                    metadata_dir=built["out"])
        with contextlib.redirect_stdout(io.StringIO()):
            dropped = chat.set_assembly_step("drop", lf.JOB_ISIC,
                                             confirm=Keyboard("yes"))
            restored = chat.set_assembly_step(
                "restore", lf.JOB_ISIC, key=["industrycat_isic"],
                using_key=["class4"], confirm=Keyboard("yes"))
            reset = chat.set_assembly_step(
                "set_key", lf.JOB_ISCO, key=["occup_isco"],
                using_key=["isco08"], confirm=Keyboard("yes"))
        self.assertIn("changed:", dropped)
        self.assertIn("changed:", restored)
        self.assertIn("industrycat_isic = class4", restored)
        self.assertIn("changed:", reset)
        plan = plan_on_disk(built["out"])
        self.assertEqual("m:1", step_of(plan, lf.JOB_ISIC)["expected"])
        self.assertEqual(["class4"], step_of(plan, lf.JOB_ISIC)["right_key"])



def build_household_occupation(root: Path) -> Path:
    """A household file and a person file that both hold an occupation
    code. The code is unique per household in the household file, so a
    1:m join on it measures clean. Every value is invented."""
    survey = Path(root) / "HOC_2020_LFS"
    stata = survey / "HOC_2020_LFS_V01_M" / "Data" / "Stata"
    houses = pd.DataFrame({"hhid": list(range(4001, 4021)),
                           "psu": [1 + i % 4 for i in range(20)],
                           "occ": [1100 + 10 * i for i in range(20)]})
    persons = pd.DataFrame([{"hhid": 4001 + i, "pid": pid,
                             "occ": 1100 + 10 * i,
                             "age": 20 + (i + pid) % 40}
                            for i in range(20) for pid in (1, 2, 3)])
    labels = {"hhid": "Household identifier", "pid": "Person line number",
              "psu": "Primary sampling unit",
              "occ": "Occupation of the household head (ISCO)",
              "age": "Age in years"}
    write_dta(stata / "hh.dta", houses,
              {k: v for k, v in labels.items() if k in houses.columns})
    write_dta(stata / "persons.dta", persons,
              {k: v for k, v in labels.items() if k in persons.columns})
    return survey


HOUSEHOLD_OCCUPATION_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "labor",
     "concepts": ["age", "occupation", "household and person keys"],
     "note": "Three persons per household."},
]}


class TestThePrepChatReadsTheMasterOfAOneToManyMerge(unittest.TestCase):
    """Point 2 in the prep chat, for a 1:m merge. The running master is
    the unique side, so its key columns follow the primary-key rule in
    the role of the file that brings them in."""

    def chat_for(self, builder, answer):
        import prep_tools  # noqa: PLC0415

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        built = assemble(Path(tmp.name), builder,
                         lambda s: next(Path(s).glob("*/Data/Stata")),
                         answer)
        return built, prep_tools.PrepTools(built["survey"],
                                           metadata_dir=built["out"])

    def test_a_household_key_still_changes(self):
        """hh.dta is the master and the person roster joins it 1:m on
        hhid. Setting that key again passes the check."""
        built, chat = self.chat_for(
            assembly_fixtures.build_household_person_job,
            assembly_fixtures.HOUSEHOLD_PERSON_JOB_ANSWER)
        self.assertEqual("1:m", step_of(plan_on_disk(built["out"]),
                                        "persons.dta")["expected"])
        keyboard = Keyboard("yes")
        with contextlib.redirect_stdout(io.StringIO()):
            answer = chat.set_assembly_step("set_key", "persons.dta",
                                            key=["hhid"], confirm=keyboard)
        self.assertIn("changed:", answer)
        self.assertEqual(1, len(keyboard.prompts))

    def test_an_occupation_code_on_the_household_master_goes_to_the_person(
            self):
        """The counts accept occ: the household file is unique on it and
        the join is 1:m. The rule refuses it, because it would identify
        the rows of a survey file.

        CHANGED (2026-09-18, flags). Was
        test_an_occupation_code_cannot_key_the_household_master. The
        occupation code is a flag now, so the chat asks the person, and a
        "no" leaves the plan as it was."""
        built, chat = self.chat_for(build_household_occupation,
                                    HOUSEHOLD_OCCUPATION_ANSWER)
        before = plan_on_disk(built["out"])
        self.assertEqual("hh.dta", before["master"])
        self.assertEqual("1:m", step_of(before, "persons.dta")["expected"])
        keyboard = Keyboard("no")
        with contextlib.redirect_stdout(io.StringIO()):
            answer = chat.set_assembly_step("set_key", "persons.dta",
                                            key=["occ"], confirm=keyboard)
        self.assertNotIn("occ is refused", answer)
        self.assertIn("did not confirm", answer)
        self.assertEqual(1, len(keyboard.prompts))
        self.assertEqual(before, plan_on_disk(built["out"]))


if __name__ == "__main__":
    unittest.main()
