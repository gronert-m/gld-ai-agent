"""Tests for the flags, the measured blocks and the reasoned path.

The owner's words: "a lot of this involves semantics, and the code, idk
the safety checks could just cancel out a lot of valuable things because
it didnt understand it", and "the LLM also reasons whats the path for
identifying the set... what it would test and if the test fails with
duplicates, LLM reasons again". He approved the design: what the code
reads from words is a flag, only measured facts block, and every key
attempt carries the model's reason.

No model and no network. Scripted agents stand where the model stands.
Every test runs the real session, the real flags, the real measurements,
the real links and the real plan, in both directions: a flagged column
can key a file with a reason, and a measured block holds whatever the
model says.

Every test in this file fails at 6fa9853 except five guards in
TestOnlyMeasuredFactsBlock: the control join, blocks (ii) and (iii), and
the two tests of block (iv). 6fa9853 already had those blocks, and the
owner's design keeps them, so the guards pass there by design.
"""
from __future__ import annotations

import json
import re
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
import dataset_classification as dc  # noqa: E402
import duplicate_agent as dup_agent  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402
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


def row(name, role, reason):
    return {"variable": name, "role": role, "reason": reason}


# The universes a model submits for the flags fixture. A careless model
# puts every flagged column in; the code must not stop them, and it must
# ask for a reason for each flag the key keeps.
FLAG_UNIVERSE = {
    lf.FLG_PERSONS: [
        row("psu", kc.SAMPLING_UNIT, "the label says primary sampling unit"),
        row("hhno", kc.HOUSEHOLD, "the label says household number"),
        row("line", kc.PERSON_LINE, "the label says line number"),
        row("sex", kc.PERSON_LINE, "the members of a household differ in "
                                   "sex"),
        row("age", kc.PERSON_LINE, "the members of a household differ in "
                                   "age"),
        row("q31", kc.INTERVIEW, "75 distinct whole numbers in 75 rows"),
        row("v9", kc.PERSON_LINE, "no label, two categories per member"),
        row("hh_serial3", kc.HOUSEHOLD, "the label says household serial"),
        row("note", kc.INTERVIEW, "a text per row")],
    lf.FLG_JOBS: [
        row("hhid", kc.HOUSEHOLD, "the label says household identifier"),
        row("pid", kc.PERSON_LINE, "the label says person line number"),
        row("jobno", kc.INTERVIEW, "the label says job number: it numbers "
                                   "the jobs of one person")],
    lf.FLG_HOUSEHOLDS: [
        row("hhid_r", kc.HOUSEHOLD, "the household identifier as the "
                                    "office received it"),
        row("strat_v", kc.STRATUM, "the code of the stratum"),
        row("hhno", kc.HOUSEHOLD, "the household number inside the "
                                  "stratum")],
}


def flag_session(stata: Path, **options) -> key_agent.KeySession:
    """A session on the flags fixture, every universe submitted."""
    reader = key_tools.DatasetReader(stata)
    session = key_agent.KeySession(reader, reader.names(), **options)
    for dataset, variables in FLAG_UNIVERSE.items():
        session.dispatch("submit_universe", {"dataset": dataset,
                                             "variables": variables})
    return session


# ---------------------------------------------------------------------------
# a flag never stops a column, and a kept flag needs the model's reason
# ---------------------------------------------------------------------------


class TestAFlaggedColumnKeysAFileWithAReason(unittest.TestCase):
    """The model measures a flagged column. submit_key refuses the key
    until the model gives a reason for each flag, then records the key
    with the flag and the reason, where the person reads both."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.stata = lf.flags_stata_dir(lf.build_flags(Path(cls._tmp.name)))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def check(self, dataset, key, flagged, words, level="person"):
        """Measure, be refused, give the reasons, be recorded."""
        session = flag_session(self.stata)
        answer = json.loads(session.dispatch("measure_key", {
            "dataset": dataset, "columns": key,
            "reason": "the smallest set the design allows"}))
        self.assertEqual(1, session.measurement_count)
        self.assertTrue(answer["unique"])
        named = {r["column"]: " ".join(r["flags"])
                 for r in answer["flagged_columns"]}
        self.assertEqual(set(flagged), set(named))
        for column in flagged:
            self.assertIn(words[column], named[column])
        refused = session.dispatch("submit_key", {
            "dataset": dataset, "columns": key, "level": level})
        self.assertIn(f"submit_key refused the key of {dataset}", refused)
        for column in flagged:
            self.assertIn(f"{column}: flag, ", refused)
            self.assertIn(words[column], refused)
        self.assertNotIn(dataset, session.submissions)
        reasons = {column: f"the design numbers rows by {column}"
                   for column in flagged}
        recorded = session.dispatch("submit_key", {
            "dataset": dataset, "columns": key, "level": level,
            "flag_reasons": reasons})
        self.assertTrue(recorded.startswith(f"recorded for {dataset}"),
                        recorded)
        record = session.submissions[dataset]
        self.assertEqual(key, record["primary_key"])
        self.assertEqual(key_agent.UNIQUE_KEY, record["status"])
        kept = {r["column"]: r for r in record["flags"]}
        self.assertEqual(set(flagged), set(kept))
        for column in flagged:
            self.assertEqual(reasons[column], kept[column]["model_reason"])
            self.assertIn(words[column], " ".join(kept[column]["flags"]))
        # The universe table carries the flag too, and the report shows
        # the flag with the model's reason.
        table = {r["variable"]: r for r in record["universe"]}
        text = "\n".join(key_agent.universe_lines(record))
        for column in flagged:
            self.assertTrue(table[column]["may_key"])
            self.assertIn(words[column], json.dumps(table[column]["flags"]))
            self.assertIn(f"the model keeps it: {reasons[column]}", text)
        return session, record

    def test_monthly_pay_keys_a_file_with_a_reason(self):
        """q31 says nothing by its name. Its label, "Monthly pay (pesos)",
        gives the money flag, and the flag does not stop it."""
        self.check(lf.FLG_PERSONS, ["q31"], ["q31"],
                   {"q31": "the label says it is an amount of money"},
                   level="person")

    def test_sex_and_age_key_a_person_file_with_a_reason(self):
        session, _ = self.check(
            lf.FLG_PERSONS, ["psu", "hhno", "sex", "age"], ["sex", "age"],
            {"sex": "the name says it is the sex of the person",
             "age": "the name says it is the age of the person"})
        # A reason for one flag is not a reason for the other.
        session = flag_session(self.stata)
        answer = session.dispatch("submit_key", {
            "dataset": lf.FLG_PERSONS,
            "columns": ["psu", "hhno", "sex", "age"], "level": "person",
            "flag_reasons": {"sex": "the members differ in sex"}})
        self.assertIn("age: flag, ", answer)
        self.assertNotIn("sex: flag, ", answer)
        self.assertEqual({}, session.submissions)

    def test_a_job_number_keys_a_job_file_with_a_reason(self):
        """"jobno | Job number" reads as the employment of the person to a
        word list. In a job file it numbers the rows."""
        self.check(lf.FLG_JOBS, ["hhid", "pid", "jobno"], ["jobno"],
                   {"jobno": "the name says it is the employment of the "
                             "person"}, level="job")

    def test_categories_male_and_female_flag_an_unlabelled_column(self):
        """v9 has no label and a name that says nothing. Its categories
        say it is the sex of the person, and the view says so."""
        session, _ = self.check(
            lf.FLG_PERSONS, ["psu", "hhno", "line", "v9"], ["v9"],
            {"v9": "its categories read as the sex of the person"})
        lines = {l.split(" | ")[0].strip(): l for l in
                 key_agent.variable_view_text(session, lf.FLG_PERSONS)}
        self.assertIn("v9 | (no label) |", lines["v9"])
        self.assertIn("categories: 1 = Male; 2 = Female", lines["v9"])
        self.assertIn("flag: its categories read as the sex of the person",
                      lines["v9"])

    def test_household_id_received_keys_a_file_with_a_reason(self):
        """The money words stopped "Household ID received" at 6fa9853."""
        self.check(lf.FLG_HOUSEHOLDS, ["hhid_r"], ["hhid_r"],
                   {"hhid_r": "the label says it is an amount of money"},
                   level="household")

    def test_value_of_the_stratum_keys_a_file_with_a_reason(self):
        """The money words stopped "Value of the stratum" at 6fa9853."""
        self.check(lf.FLG_HOUSEHOLDS, ["strat_v", "hhno"], ["strat_v"],
                   {"strat_v": "the label says it is an amount of money"},
                   level="household")

    def test_a_key_without_a_flag_needs_no_reason(self):
        """The direction that must not block correct work: a key of
        unflagged columns is recorded at once."""
        session = flag_session(self.stata)
        answer = session.dispatch("submit_key", {
            "dataset": lf.FLG_PERSONS, "columns": ["psu", "hhno", "line"],
            "level": "person"})
        self.assertTrue(answer.startswith("recorded for"), answer)
        self.assertEqual([], session.submissions[lf.FLG_PERSONS]["flags"])

    def test_the_other_tools_name_the_flags(self):
        session = flag_session(self.stata)
        explained = json.loads(session.dispatch("explain_duplicates", {
            "dataset": lf.FLG_PERSONS, "key": ["psu", "sex"],
            "reason": "does sex separate the members?"}))
        self.assertEqual(["sex"], [r["column"] for r in
                                   explained["flagged_columns"]])
        ranked = {r["column"]: r for r in
                  explained["columns_that_would_split_them"]}
        self.assertIn("the name says it is the age of the person",
                      ranked["age"]["flags"])
        self.assertNotIn("flags", ranked["hhno"])
        compared = json.loads(session.dispatch("compare_columns", {
            "file_a": lf.FLG_PERSONS, "file_b": lf.FLG_PERSONS,
            "column": "q31"}))
        self.assertEqual({lf.FLG_PERSONS},
                         {r["dataset"] for r in compared["flagged_columns"]})
        self.assertIn("amount of money",
                      json.dumps(compared["flagged_columns"]))

    def test_the_answer_to_the_universe_marks_flags_and_the_block(self):
        reader = key_tools.DatasetReader(self.stata)
        session = key_agent.KeySession(reader, reader.names())
        answer = session.dispatch("submit_universe", {
            "dataset": lf.FLG_PERSONS,
            "variables": FLAG_UNIVERSE[lf.FLG_PERSONS]})
        self.assertIn("sex [person line]: flag, the name says it is the "
                      "sex of the person", answer)
        self.assertIn("hh_serial3 [household]: never a key, the values say "
                      "75 of its values have a fractional part", answer)
        self.assertEqual(["psu", "hhno", "line", "sex", "age", "q31", "v9",
                          "note"], session.allowed_names(lf.FLG_PERSONS))


class TestTheFlagsInKeyColumns(unittest.TestCase):
    """The flag kinds, read from words, categories and the spread."""

    def test_the_money_flag_reads_the_name_and_the_label(self):
        for name, label in (("pay", ""), ("q31", "Monthly pay (pesos)"),
                            ("hhid_r", "Household ID received"),
                            ("strat_v", "Value of the stratum")):
            for purpose in kc.PURPOSES:
                with self.subTest(name=name, purpose=purpose):
                    found = kc.decide(name, label, purpose)
                    self.assertTrue(found.allowed, found.reason)
                    self.assertEqual([kc.MONEY_FLAG],
                                     [f.kind for f in found.flags])

    def test_the_categories_give_the_person_flag_in_a_primary_key(self):
        for categories, topic in ((["Male", "Female"], "sex"),
                                  (["Married", "Never married", "Widowed"],
                                   "marital status"),
                                  (["Head", "Spouse", "Son or daughter"],
                                   "relationship to the head"),
                                  (["Employed", "Unemployed",
                                    "Out of labour force"], "employment")):
            with self.subTest(topic=topic):
                found = kc.decide("v9", "", categories=categories)
                self.assertTrue(found.allowed)
                self.assertEqual([kc.PERSON_FLAG],
                                 [f.kind for f in found.flags])
                self.assertIn(topic, found.flags[0].reason)
                # A join key and a lookup's key read no trait.
                self.assertEqual((), kc.decide(
                    "v9", "", kc.JOIN_KEY, categories=categories).flags)
                self.assertEqual((), kc.decide(
                    "v9", "", kc.PRIMARY_KEY, kc.AGGREGATE,
                    categories=categories).flags)

    def test_the_area_type_and_a_region_get_no_flag(self):
        for categories in (["Municipal", "Non-municipal"], ["Urban", "Rural"],
                           ["North", "South", "East"], ["Female-headed"]):
            with self.subTest(categories=categories):
                self.assertEqual((), kc.decide("area", "Area",
                                               categories=categories).flags)

    def test_the_spread_test_flags_and_never_blocks(self):
        profile = {"numeric": True, "fractional_values": 0, "distinct": 200,
                   "digit_widths": 4, "range_fill": 0.01,
                   "round_share": 0.9}
        found = kc.decide("menage_no", "Montant du loyer", profile=profile)
        self.assertTrue(found.allowed)
        self.assertEqual([kc.QUANTITY_FLAG], [f.kind for f in found.flags])
        self.assertEqual("", kc.column_refusal(profile))

    def test_fractional_values_are_the_one_block_here(self):
        profile = {"numeric": True, "fractional_values": 3, "distinct": 3}
        found = kc.decide("hhid", "Household identifier", profile=profile)
        self.assertFalse(found.allowed)
        self.assertEqual(kc.FRACTIONAL_BLOCK, found.block)
        self.assertIn("does not merge safely in Stata", found.reason)
        lifted = kc.decide("hhid", "Household identifier", profile=profile,
                           overridden=True)
        self.assertTrue(lifted.allowed)
        self.assertTrue(lifted.person_decision)
        # A person's decision on a flagged column changes nothing.
        flagged = kc.decide("age", "Age in years", overridden=True)
        self.assertFalse(flagged.person_decision)
        self.assertEqual([kc.PERSON_FLAG], [f.kind for f in flagged.flags])

    def test_the_rule_speaks_to_you_and_names_the_name_for_money(self):
        text = kc.describe_rule()
        self.assertNotIn("The model", text)
        self.assertNotIn("the model", text)
        self.assertIn("You name these variables", text)
        self.assertIn("Money, an amount or a rate, read from the name or the "
                      "label", text)
        self.assertIn("A flag never stops a column", text)
        for block in ("A key that repeats", "many-to-many",
                      "share no value", "fractional part"):
            self.assertIn(block, text)


# ---------------------------------------------------------------------------
# only measured facts block: (i) to (iv)
# ---------------------------------------------------------------------------

LINK_UNIVERSE = {
    lf.LNK_PERSONS: [
        row("hhid", kc.HOUSEHOLD, "the label says household identifier"),
        row("pid", kc.PERSON_LINE, "the label says person line number"),
        row("code", kc.GEOGRAPHY, "the label says area code")],
    lf.LNK_CODES: [row("code", kc.GEOGRAPHY,
                       "the label says area code, one row per area")],
}

# Every column the model named, lifted by a person. Only block (iv) can
# be lifted, so this changes the decimal case and no other.
ALL_OVERRIDES = {(lf.LNK_PERSONS, "code"), (lf.LNK_CODES, "code"),
                 (lf.LNK_PERSONS, "hhid"), (lf.LNK_PERSONS, "pid")}


def assemble_links(root: Path, case: str, overrides=(),
                   code_label: str = "Area code") -> dict:
    """The prep path on one link case, with a scripted agent."""
    survey = lf.build_link_blocks(root, case, code_label)
    stata = lf.link_blocks_stata_dir(survey)
    out = root / "out"
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(lf.LNK_ANSWER))
    reader = key_tools.DatasetReader(stata)
    session = key_agent.KeySession(reader, reader.names(),
                                   overrides=set(overrides))
    runner = fakes.GreedySearch(session, universe=LINK_UNIVERSE)
    result = assembly.run(survey.name, stata, out, classification, runner,
                          records=records, confirm=lambda lines: True,
                          reader=reader, session=session)
    return {"result": result, "session": session, "reader": reader}


class TestOnlyMeasuredFactsBlock(unittest.TestCase):
    """Blocks (i) to (iv), through the key session and through find_links
    and the plan. The model's words, its flag reasons and a person's
    decision do not lift (i), (ii) or (iii). A person's decision lifts
    (iv), and only (iv)."""

    def run_case(self, case, overrides=(), code_label="Area code"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return assemble_links(Path(tmp.name), case, overrides, code_label)

    def link_to_codes(self, built):
        return [l for l in built["result"]["links"]
                if l["right_dataset"] == lf.LNK_CODES]

    def test_the_control_case_joins(self):
        """The direction that must not block correct work."""
        built = self.run_case("match")
        steps = built["result"]["steps"]
        self.assertEqual([(lf.LNK_CODES, ["code"], "m:1")],
                         [(s["input"], s["key"], s["expected"])
                          for s in steps])
        self.assertEqual(key_agent.NAMES_MATCH,
                         self.link_to_codes(built)[0]["status"])

    def test_a_flag_never_stops_a_join_and_the_link_carries_it(self):
        """The join column's label, "Value of the area", holds a money
        word on both sides. At 6fa9853 that refused the column, and the
        lookup was left out. The flag stops nothing: the join is measured
        and made, and the link names the flag with the model's universe
        reason for each side.

        CHANGED (2026-09-18, key report). The field that holds the
        model's universe reason was model_reason, the name of the key
        record's field for the model's reason for a flag. It is
        universe_reason now, so the two reasons never read as one. The
        test reads the new name and checks that the old one is gone."""
        built = self.run_case("match", code_label="Value of the area")
        link = self.link_to_codes(built)[0]
        self.assertEqual(key_agent.NAMES_MATCH, link["status"])
        self.assertEqual([(lf.LNK_CODES, ["code"], "m:1")],
                         [(s["input"], s["key"], s["expected"])
                          for s in built["result"]["steps"]])
        self.assertEqual([(lf.LNK_PERSONS, "code"), (lf.LNK_CODES, "code")],
                         [(row["dataset"], row["column"])
                          for row in link["flags"]])
        for row in link["flags"]:
            self.assertIn("amount of money", row["flags"][0])
            self.assertTrue(row["universe_reason"].startswith(
                "the label says area code"))
            self.assertNotIn("model_reason", row)

    def no_join(self, built):
        """The U datasets with no join, and the measured blocks that
        refused their join attempts.

        CHANGED (2026-09-19, every U dataset needs a join). The tests of
        blocks (i) to (iii) read the dataset from left_out with the
        block as its status. A U dataset is never left out now: the
        scripted agent submits the join, the block refuses it, and the
        plan names the dataset in no_join, with the refused attempts and
        their measured statuses. The same block must stop the same join.
        """
        return [[g["dataset"], g["status"],
                 sorted({a["status"] for a in g.get("attempts") or []})]
                for g in built["result"]["no_join"]]

    def test_i_a_key_that_repeats_is_never_a_key(self):
        for overrides in ((), ALL_OVERRIDES):
            with self.subTest(overrides=bool(overrides)):
                built = self.run_case("repeat", overrides)
                record = next(k for k in built["result"]["keys"]
                              if k["dataset"] == lf.LNK_CODES)
                self.assertEqual(key_agent.NOT_UNIQUE, record["status"])
                self.assertEqual([], record["primary_key"])
                # CHANGED (2026-10-29, the code leaves repeated keys out).
                # The test asserted no link, no step, the lookup in
                # no_join with an m:m attempt, and the status
                # "incomplete". The key record still says the code
                # repeats, as above. Code 2 holds two different rows, so
                # the code now leaves both out of the merge with no model
                # call. The lookup then holds each code once and joins
                # m:1, and the board asks for a review of the code left
                # out.
                self.assertEqual([(lf.LNK_CODES, ["code"], "m:1")],
                                 [(s["input"], s["key"], s["expected"])
                                  for s in built["result"]["steps"]])
                # The link reads the lookup after the rule, as the joins
                # do, so it now confirms the code once code 2 is out.
                self.assertEqual([key_agent.NAMES_MATCH],
                                 [link["status"] for link
                                  in self.link_to_codes(built)])
                self.assertEqual([], built["result"]["left_out"])
                self.assertEqual([], self.no_join(built))
                entry = next(e for e in built["result"]["duplicate_rules"]
                             if e["dataset"] == lf.LNK_CODES)
                self.assertEqual({"columns": ["code"], "keys": 1,
                                  "rows": 2},
                                 dup_agent.left_out_of(entry))
                self.assertIn("1 key(s) of codes.dta left out of the merge",
                              built["result"]["review_reason"])
                self.assertEqual("planned", built["result"]["status"])
        # Through the key session: the model says the key is unique and
        # explains every flag. The record is measured, not believed.
        # CHANGED (2026-10-29): after the run the session reads the data
        # after the code's rule, where code 2 is gone. The session is
        # given the raw files again, so it measures what the file holds.
        session = built["session"]
        session.apply_resolutions({}, reader=built["reader"])
        session.dispatch("submit_key", {
            "dataset": lf.LNK_CODES, "columns": ["code"],
            "level": "household", "note": "this key is unique",
            "flag_reasons": {"code": "it is the code of the table"}})
        record = session.submissions[lf.LNK_CODES]
        self.assertEqual(key_agent.NOT_UNIQUE, record["status"])
        self.assertFalse(record["unique"])
        self.assertEqual(1, record["duplicates"])
        self.assertEqual(1, record["duplicate_groups"])

    def test_ii_an_m_to_m_join_is_never_made(self):
        for overrides in ((), ALL_OVERRIDES):
            with self.subTest(overrides=bool(overrides)):
                built = self.run_case("m:m", overrides)
                record = next(k for k in built["result"]["keys"]
                              if k["dataset"] == lf.LNK_CODES)
                self.assertEqual(key_agent.UNIQUE_KEY, record["status"])
                link = self.link_to_codes(built)[0]
                self.assertEqual(key_agent.MANY_TO_MANY, link["status"])
                self.assertEqual("m:m", link["measured"]["cardinality"])
                self.assertEqual("", link["expected_cardinality"])
                self.assertEqual([], built["result"]["steps"])
                self.assertEqual([], built["result"]["left_out"])
                self.assertEqual([[lf.LNK_CODES, key_agent.NO_JOIN,
                                   [key_agent.MANY_TO_MANY]]],
                                 self.no_join(built))

    def test_iii_a_join_whose_sides_share_no_value_is_never_made(self):
        for overrides in ((), ALL_OVERRIDES):
            with self.subTest(overrides=bool(overrides)):
                built = self.run_case("no_overlap", overrides)
                link = self.link_to_codes(built)[0]
                self.assertEqual(key_agent.NO_OVERLAP, link["status"])
                self.assertEqual(0, link["measured"]["distinct_shared"])
                self.assertEqual([], built["result"]["steps"])
                self.assertEqual([], built["result"]["left_out"])
                self.assertEqual([[lf.LNK_CODES, key_agent.NO_JOIN,
                                   [key_agent.NO_OVERLAP]]],
                                 self.no_join(built))

    def test_iv_a_decimal_column_is_never_a_key_column(self):
        built = self.run_case("decimal")
        # find_links: the person file's code holds one decimal value, so
        # no link reads it, and the lookup is not joined.
        self.assertEqual([], [l for l in self.link_to_codes(built)
                              if l["status"] in key_agent.CONFIRMED_LINKS])
        self.assertEqual([], built["result"]["steps"])
        # The key session refuses it for every tool, whatever the model
        # says about it.
        session = built["session"]
        before = session.measurement_count
        for tool, args in (
                ("measure_key", {"columns": ["hhid", "code"]}),
                ("explain_duplicates", {"key": ["hhid", "code"]}),
                ("submit_key", {"columns": ["hhid", "code"],
                                "level": "person",
                                "note": "the code is a whole-number code",
                                "flag_reasons": {"code": "a code"}})):
            with self.subTest(tool=tool):
                answer = session.dispatch(tool, dict(
                    args, dataset=lf.LNK_PERSONS,
                    reason="the model is sure"))
                self.assertIn("code is refused as a key column", answer)
                self.assertIn("fractional part", answer)
        self.assertEqual(before, session.measurement_count)
        self.assertEqual(["hhid", "pid"],
                         session.submissions[lf.LNK_PERSONS]["key"])

    def test_iv_a_persons_decision_lifts_the_decimal_block(self):
        built = self.run_case("decimal", {(lf.LNK_PERSONS, "code")})
        link = self.link_to_codes(built)[0]
        self.assertEqual(key_agent.NAMES_MATCH, link["status"])
        self.assertEqual([(lf.LNK_CODES, ["code"], "m:1")],
                         [(s["input"], s["key"], s["expected"])
                          for s in built["result"]["steps"]])
        session = built["session"]
        answer = json.loads(session.dispatch("measure_key", {
            "dataset": lf.LNK_PERSONS, "columns": ["hhid", "pid", "code"],
            "reason": "the person allowed code"}))
        self.assertTrue(answer["unique"])
        table = {r["variable"]: r for r in
                 session.universe_table(lf.LNK_PERSONS)}
        self.assertIn("person's decision", table["code"]["person_decision"])


# ---------------------------------------------------------------------------
# the reasoned path
# ---------------------------------------------------------------------------


class TestTheReasonedPath(unittest.TestCase):
    """Every attempt in order, with its reason, its flags and its outcome
    in counts. A refused attempt is part of the path."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.stata = lf.flags_stata_dir(lf.build_flags(Path(cls._tmp.name)))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    PLAN = [{"columns": ["psu", "hhno"],
             "why": "a household is numbered inside its sampling unit"},
            {"columns": ["psu", "hhno", "line"],
             "why": "a person is a roster line of a household"}]

    def walk(self):
        """A model that tries a blocked column, forgets a reason, then
        grows the key with explain_duplicates, and submits."""
        reader = key_tools.DatasetReader(self.stata)
        session = key_agent.KeySession(reader, [lf.FLG_PERSONS])
        answer = session.dispatch("submit_universe", {
            "dataset": lf.FLG_PERSONS,
            "variables": FLAG_UNIVERSE[lf.FLG_PERSONS],
            "test_plan": self.PLAN})
        self.assertIn("recorded the test plan: 2 key set(s).", answer)
        session.dispatch("measure_key", {
            "dataset": lf.FLG_PERSONS, "columns": ["hh_serial3", "line"],
            "reason": "the label says household serial"})
        session.dispatch("measure_key", {
            "dataset": lf.FLG_PERSONS, "columns": ["psu"]})
        runner = fakes.GreedySearch(
            session, explain=True,
            order={lf.FLG_PERSONS: ["psu", "hhno", "sex", "age"]})
        key_agent.run_key_agent(session, runner, lf.FLG_SURVEY)
        return session, session.submissions[lf.FLG_PERSONS]

    def test_the_record_carries_the_test_plan_and_the_path(self):
        _, record = self.walk()
        self.assertEqual(self.PLAN, record["test_plan"])
        path = record["path"]
        self.assertEqual(list(range(1, len(path) + 1)),
                         [step["step"] for step in path])
        self.assertEqual(
            [("measure_key", ["hh_serial3", "line"]),
             ("measure_key", ["psu"]),
             ("measure_key", ["psu"]),
             ("explain_duplicates", ["psu"]),
             ("measure_key", ["psu", "hhno"]),
             ("explain_duplicates", ["psu", "hhno"]),
             ("measure_key", ["psu", "hhno", "sex"]),
             ("explain_duplicates", ["psu", "hhno", "sex"]),
             ("measure_key", ["psu", "hhno", "sex", "age"]),
             ("submit_key", ["psu", "hhno", "sex", "age"])],
            [(step["tool"], step["columns"]) for step in path])

    def test_each_step_keeps_the_reason_the_flags_and_the_counts(self):
        _, record = self.walk()
        path = record["path"]
        refused = path[0]
        self.assertTrue(refused["outcome"].startswith(
            "refused: hh_serial3 is refused as a key column"),
            refused["outcome"])
        self.assertEqual("the label says household serial",
                         refused["reason"])
        self.assertEqual(key_agent.NO_REASON, path[1]["reason"])
        self.assertRegex(path[1]["outcome"],
                         r"^\d+ duplicate rows in \d+ groups, of 75 rows$")
        self.assertIn("duplicate row(s) left", path[3]["outcome"])
        self.assertIn("the best column to add is", path[3]["outcome"])
        self.assertEqual("unique in 75 rows", path[8]["outcome"])
        self.assertEqual(["sex", "age"],
                         [f["column"] for f in path[8]["flags"]])
        submitted = path[9]
        self.assertEqual("recorded, unique in 75 rows",
                         submitted["outcome"])
        self.assertEqual(
            ["the scripted agent keeps it: the measured key needs it to "
             "identify a row"] * 2,
            [f["model_reason"] for f in submitted["flags"]])
        # The scripted agent gives a reason with every measurement, and
        # its submission carries no note.
        for step in path[2:9]:
            self.assertNotEqual(key_agent.NO_REASON, step["reason"])
        self.assertEqual(key_agent.NO_REASON, submitted["reason"])

    def test_a_refused_submission_is_on_the_path(self):
        reader = key_tools.DatasetReader(self.stata)
        session = key_agent.KeySession(reader, [lf.FLG_JOBS])
        session.dispatch("submit_universe", {
            "dataset": lf.FLG_JOBS, "variables": FLAG_UNIVERSE[lf.FLG_JOBS]})
        session.dispatch("submit_key", {
            "dataset": lf.FLG_JOBS, "columns": ["hhid", "pid", "jobno"],
            "level": "job", "note": "one row per job"})
        session.dispatch("submit_key", {
            "dataset": lf.FLG_JOBS, "columns": ["hhid", "pid", "jobno"],
            "level": "job", "note": "one row per job",
            "flag_reasons": {"jobno": "it numbers the jobs of a person"}})
        path = session.submissions[lf.FLG_JOBS]["path"]
        self.assertEqual(["submit_key", "submit_key"],
                         [step["tool"] for step in path])
        self.assertTrue(path[0]["outcome"].startswith(
            "refused: submit_key refused the key of jobs.dta"))
        self.assertEqual("one row per job", path[0]["reason"])
        self.assertEqual("recorded, unique in 60 rows", path[1]["outcome"])

    def test_path_lines_render_the_path(self):
        _, record = self.walk()
        lines = key_agent.path_lines(record)
        self.assertEqual(len(record["path"]), len(lines))
        # The reason comes before the result, in the order of the model's
        # thinking.
        self.assertTrue(lines[0].startswith(
            "1. measure_key hh_serial3 line. Reason: the label says "
            "household serial. Result: refused: hh_serial3 is refused as a "
            "key column of persons.dta"), lines[0])
        self.assertTrue(lines[1].startswith(
            "2. measure_key psu. Reason: no reason given. Result: "),
            lines[1])
        self.assertRegex(lines[1], r"Result: \d+ duplicate rows in \d+ "
                                   r"groups, of 75 rows\.$")
        self.assertIn("Flags: sex, the name says it is the sex of the "
                      "person; age, the name says it is the age of the "
                      "person.", lines[8])
        self.assertTrue(lines[9].startswith(
            "10. submit_key psu hhno sex age. Reason: no reason given. "
            "Result: recorded, unique in 75 rows."), lines[9])
        self.assertIn("(the model: the scripted agent keeps it", lines[9])
        for line, number in zip(lines, range(1, len(lines) + 1)):
            self.assertTrue(line.startswith(f"{number}. "), line)

    def test_universe_lines_render_the_universe_and_the_plan(self):
        _, record = self.walk()
        lines = key_agent.universe_lines(record)
        self.assertEqual("| variable | role | the model's reason | flags |",
                         lines[0])
        by_name = {l.split(" | ")[0].lstrip("| "): l for l in lines[2:]
                   if l.startswith("| ")}
        self.assertIn("| psu | sampling unit | the label says primary "
                      "sampling unit | none |", lines)
        self.assertIn("block: the values say 75 of its values have a "
                      "fractional part", by_name["hh_serial3"])
        self.assertIn("flag: the name says it is the sex of the person; "
                      "the model keeps it: the scripted agent keeps it",
                      by_name["sex"])
        tail = lines[lines.index("Test plan:"):]
        self.assertEqual(["Test plan:",
                          "1. psu hhno: a household is numbered inside its "
                          "sampling unit.",
                          "2. psu hhno line: a person is a roster line of a "
                          "household."], tail)

    def test_a_missing_reason_and_a_missing_plan_are_tolerated(self):
        reader = key_tools.DatasetReader(self.stata)
        session = key_agent.KeySession(reader, [lf.FLG_HOUSEHOLDS])
        answer = session.dispatch("submit_universe", {
            "dataset": lf.FLG_HOUSEHOLDS,
            "variables": FLAG_UNIVERSE[lf.FLG_HOUSEHOLDS]})
        self.assertIn("No test plan was given", answer)
        session.dispatch("measure_key", {"dataset": lf.FLG_HOUSEHOLDS,
                                         "columns": ["hhno"]})
        record = session.unsolved_record(lf.FLG_HOUSEHOLDS, "no submission")
        self.assertEqual([], record["test_plan"])
        self.assertEqual(key_agent.NO_REASON, record["path"][0]["reason"])
        self.assertIn("Test plan: the model gave none.",
                      key_agent.universe_lines(record))

    def test_the_schemas_ask_for_the_reasons_and_the_plan(self):
        schemas = {t["name"]: t["input_schema"]
                   for t in key_agent.TOOL_SCHEMAS}
        self.assertIn("reason", schemas["measure_key"]["required"])
        self.assertIn("reason", schemas["explain_duplicates"]["required"])
        self.assertIn("test_plan", schemas["submit_universe"]["required"])
        self.assertIn("flag_reasons", schemas["submit_key"]["properties"])

    def test_the_prompt_says_how_to_work(self):
        text = " ".join(key_agent.SYSTEM.split())
        for said in ("give test_plan", "the smallest set", "call "
                     "explain_duplicates", "Reason about why the rows "
                     "repeat", "Give a reason with every", "flag_reasons",
                     "Only measured facts block"):
            self.assertIn(said, text)
        self.assertLess(len(text.split()), 650)

    def test_the_prompt_puts_the_design_variables_before_a_flag(self):
        # A flag no longer stops a column, so the prompt keeps the model on
        # the design variables first. It is advice: the code refuses
        # nothing for it.
        text = " ".join(key_agent.SYSTEM.split())
        self.assertIn("Test the design variables first.", text)
        self.assertIn("When a design variable and a flagged column both "
                      "make the key unique, keep the design variable.", text)


# ---------------------------------------------------------------------------
# the boundary: no data value reaches the model or the record
# ---------------------------------------------------------------------------


class TestNoValueReachesTheModelOrTheRecord(unittest.TestCase):
    """The sentinels sit in data cells of q31, which the model measures
    and keeps, and of note, which the model measures. Category texts and
    counts do reach the prompt. Values never do."""

    def test_the_sentinels_reach_no_prompt_answer_flag_path_or_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            stata = lf.flags_stata_dir(lf.build_flags(Path(tmp)))
            reader = key_tools.DatasetReader(stata)
            frame = reader.frame(lf.FLG_PERSONS)
            # The guard is worth nothing if the sentinels are not there.
            self.assertEqual(float(lf.SENTINEL_NUMBER), frame["q31"].max())
            self.assertIn(lf.SENTINEL_TEXT, set(frame["note"]))
            session = key_agent.KeySession(reader, reader.names())
            prompt = key_agent.opening_prompt(session, lf.FLG_SURVEY)
            answers = [session.dispatch("submit_universe", {
                "dataset": name, "variables": variables,
                "test_plan": [{"columns": [variables[0]["variable"]],
                               "why": "start small"}]})
                for name, variables in FLAG_UNIVERSE.items()]
            for tool, args in (
                    ("measure_key", {"columns": ["q31"]}),
                    ("measure_key", {"columns": ["note"]}),
                    ("measure_key", {"columns": ["hh_serial3"]}),
                    ("explain_duplicates", {"key": ["psu"]}),
                    ("explain_duplicates", {"key": ["psu", "q31"]}),
                    ("submit_key", {"columns": ["q31"],
                                    "level": "person"}),
                    ("submit_key", {"columns": ["q31"], "level": "person",
                                    "flag_reasons": {"q31": "unique"}})):
                answers.append(session.dispatch(tool, dict(
                    args, dataset=lf.FLG_PERSONS, reason="a test")))
            answers.append(session.dispatch("compare_columns", {
                "file_a": lf.FLG_PERSONS, "file_b": lf.FLG_PERSONS,
                "column": "q31"}))
            record = session.submissions[lf.FLG_PERSONS]
            links = key_agent.find_links(reader, [record], {}, {},
                                         lf.FLG_PERSONS)
            text = "\n".join([prompt] + answers + [
                json.dumps(record, default=str), json.dumps(links),
                "\n".join(key_agent.path_lines(record)),
                "\n".join(key_agent.universe_lines(record))])
        # The measurements happened: a refusal alone would prove nothing.
        self.assertTrue(any('"distinct"' in a for a in answers))
        self.assertTrue(record["unique"])
        self.assertEqual(["q31"], [f["column"] for f in record["flags"]])
        self.assertNotIn(lf.SENTINEL_TEXT, text)
        self.assertNotIn(str(lf.SENTINEL_NUMBER), text)
        self.assertIsNone(re.search(r"\b1007\b", text))
        # Category texts and counts do reach the prompt.
        self.assertIn("categories: 1 = Male; 2 = Female", prompt)
        self.assertIn("q31 | Monthly pay (pesos) | double | whole numbers | "
                      "75 distinct | 0 missing", prompt)


if __name__ == "__main__":
    unittest.main()
