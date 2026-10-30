"""The best key, the duplicate step, and the rules that run in Stata.

The owner's words: "one more problem in the uniqueness stage, i saw that
when there are duplicates, it just doesnt flag it, it just doesnt find a
unique key. What we need to do is find the best unique key ... then
identify the duplicates based on that ... Then that should be a different
color like yellow not green. Then, after the uniqueness table, and before
the assembly we need to sort out the nature of the duplicates (this should
use llm reasoning) ... that process should be agentic, and the agent
should be given tools to assess this".

The tests run the real key session, the real duplicate session, the real
plan, the real do-file and the real reports, in both directions. No model
and no network: scripted agents stand where the models stand
(agent_fakes.GreedySearch and agent_fakes.ReadsTheDuplicates), and a
scripted adapter answers the classification. Real Stata runs one class,
and only when it is installed.

Every test here fails at e02fe3a, the work tree before this change: a key
agent that submitted no key kept an empty key with no duplicate, and
there was no duplicate step. The module imports duplicate_agent inside
each test, so each test fails on its own at e02fe3a.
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
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import dataset_classification as dc  # noqa: E402
import duplicate_fixtures as df  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402
import test_every_u_joins as every  # noqa: E402

STATA = stata_exec.find_stata_exe()
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")
SENTINELS = (df.SENTINEL_TEXT, str(df.SENTINEL_NUMBER))
# A path that starts with a drive letter, such as Y:\ or Y:/.
DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]")


def dup():
    """The duplicate step's module, imported when a test runs, so each
    test fails on its own at e02fe3a, where the module does not exist."""
    import duplicate_agent  # noqa: PLC0415

    return duplicate_agent


class RecordingUI(every.RecordingUI):
    """The recording UI of the join tests, which also keeps each table and
    each set of notes."""

    def __init__(self):
        super().__init__()
        self.tables: list[tuple] = []
        self.notes: list[tuple] = []

    def flat_table(self, columns, rows, justify=None, title=None):
        self.tables.append((list(columns), rows, justify, title))
        super().flat_table(columns, rows, justify, title)

    def footnotes(self, title, notes):
        self.notes.append((title, list(notes)))
        super().footnotes(title, notes)


def universe(rows: dict | None = None) -> dict:
    return {name: fakes.universe_rows(entries)
            for name, entries in (rows or df.UNIVERSE).items()}


def run_four(root: Path, *, agent=None, script=None, duplicates="reads",
             stata=None, keeps=(), out: Path | None = None,
             key_options: dict | None = None, confirm=None,
             unicode: bool = False) -> dict:
    """Build the survey of the four natures and run the assembly step.

    ``duplicates`` is "reads" for the scripted duplicate agent, None for
    no duplicate step (the old call), or a callable of its own.
    ``stata`` is None, "real", or a script for the in-process fake.
    ``unicode`` gives twice.dta the two column names outside ASCII.
    """
    survey = df.build_four(root, unicode=unicode)
    stata_dir = df.stata_dir(survey)
    out = out or (survey / "Work" / "harmonization-prep")
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata_dir)
    classification = dc.classify(survey.name, records, out,
                                 every.FakeAdapter(df.ANSWER))
    dc.write_reports(classification, out)
    reader = key_tools.DatasetReader(stata_dir)
    names = dc.relevant_datasets(classification, reader.names())
    session = key_agent.KeySession(reader, names)
    runner = (agent or (lambda s: fakes.GreedySearch(
        s, universe=universe(), **(key_options or {}))))(session)
    made: list = []
    options = {}
    if duplicates == "reads":
        def duplicates(dsession):
            found = fakes.ReadsTheDuplicates(dsession, df.MEANINGS,
                                             script=script)
            made.append(found)
            return found
    if duplicates is not None:
        options["duplicates"] = duplicates
    if stata == "real":
        stata_runner = stata_run.GuardedStata(survey, STATA,
                                              stata_dir=stata_dir)
    elif isinstance(stata, dict):
        stata_runner = stata_fakes.InProcessStata(Path(root) / "fake",
                                                  stata)
    else:
        stata_runner = None
    typed = list(keeps)
    panels: list[list[str]] = []

    def asked(lines):
        panels.append(list(lines))
        return True if confirm is None else confirm(lines)

    ui = RecordingUI()
    screen = io.StringIO()
    with contextlib.redirect_stdout(screen):
        result = assembly.run(
            survey.name, stata_dir, out, classification, runner,
            records=records, confirm=asked,
            ask=lambda prompt: typed.pop(0) if typed else "",
            stata=stata_runner, reader=reader, session=session, ui=ui,
            survey_root=survey, **options)
    return {"survey": survey, "stata": stata_dir, "out": out,
            "result": result, "session": session, "runner": runner,
            "dup": made[0] if made else None, "reader": reader, "ui": ui,
            "screen": screen.getvalue(), "panels": panels,
            "stata_runner": stata_runner}


def run_two(root: Path, *, duplicates="reads", stata=None, keeps=("1 3",),
            double_date: bool = False, key_options: dict | None = None,
            meanings: dict | None = None, out: Path | None = None) -> dict:
    """Build the compressed survey and run the assembly step.

    The survey holds byte, int and long columns that hold missing values,
    which pyreadstat gives the pandas object type. The arguments are the
    ones ``run_four`` takes; ``double_date`` writes intdate as a double.
    """
    survey = df.build_two(root, double_date=double_date)
    stata_dir = df.stata_dir(survey)
    out = out or (survey / "Work" / "harmonization-prep")
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata_dir)
    classification = dc.classify(survey.name, records, out,
                                 every.FakeAdapter(df.CMP_ANSWER))
    dc.write_reports(classification, out)
    reader = key_tools.DatasetReader(stata_dir)
    names = dc.relevant_datasets(classification, reader.names())
    session = key_agent.KeySession(reader, names)
    runner = fakes.GreedySearch(session, universe=universe(df.CMP_UNIVERSE),
                                **(key_options or {}))
    made: list = []
    options = {}
    if duplicates == "reads":
        def duplicates(dsession):
            found = fakes.ReadsTheDuplicates(dsession,
                                             meanings or df.CMP_MEANINGS)
            made.append(found)
            return found
    if duplicates is not None:
        options["duplicates"] = duplicates
    if stata == "real":
        stata_runner = stata_run.GuardedStata(survey, STATA,
                                              stata_dir=stata_dir)
    elif isinstance(stata, dict):
        stata_runner = stata_fakes.InProcessStata(Path(root) / "fake", stata)
    else:
        stata_runner = None
    typed = list(keeps)
    ui = RecordingUI()
    screen = io.StringIO()
    with contextlib.redirect_stdout(screen):
        result = assembly.run(
            survey.name, stata_dir, out, classification, runner,
            records=records, confirm=lambda lines: True,
            ask=lambda prompt: typed.pop(0) if typed else "",
            stata=stata_runner, reader=reader, session=session, ui=ui,
            survey_root=survey, **options)
    return {"survey": survey, "stata": stata_dir, "out": out,
            "result": result, "session": session, "runner": runner,
            "dup": made[0] if made else None, "reader": reader, "ui": ui,
            "screen": screen.getvalue()}


def key_of(result: dict, name: str) -> dict:
    return next(k for k in result["keys"] if k["dataset"] == name)


def found_of(result: dict, name: str) -> dict:
    return next(r for r in result["duplicates"]["datasets"]
                if r["dataset"] == name)


class Shared(unittest.TestCase):
    """One run of the four natures with the scripted duplicate agent and
    the in-process fake Stata, shared by the classes below."""

    built: dict = {}

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_four(Path(cls._tmp.name), stata={},
                             keeps=("1 3", "1 3", "1 3"))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()


# ---------------------------------------------------------------------------
# 1. the best key
# ---------------------------------------------------------------------------


class TestTheBestKeyIsKeptAndFlagged(unittest.TestCase):
    """The owner's case: no key is unique, and the agent submits none.
    At e02fe3a the record kept an empty key with 0 duplicates, and the
    uniqueness table showed a green row with no key."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_four(Path(cls._tmp.name), duplicates=None,
                             key_options={"submit_when_not_unique": False})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_each_record_keeps_the_best_key_it_measured(self):
        dup()
        wanted = {"persons.dta": (["hhid", "pid"], 30, 30),
                  "exact.dta": (["hhid", "pid"], 6, 6),
                  "twice.dta": (["hhid", "pid"], 5, 5),
                  "people.dta": (["hhid", "pid", "round"], 4, 3)}
        for name, (key, rows, groups) in wanted.items():
            with self.subTest(dataset=name):
                record = key_of(self.result, name)
                self.assertEqual(key, record["key"])
                self.assertEqual(key_agent.NOT_UNIQUE, record["status"])
                self.assertEqual(rows, record["duplicates"])
                self.assertEqual(groups, record["duplicate_groups"])
                self.assertTrue(record["chosen_by_code"])
                self.assertEqual([], record["submitted_key"])
                self.assertEqual([], record["primary_key"])

    def test_the_fewest_duplicates_then_the_fewest_columns_win(self):
        # persons.dta: hhid pid and hhid pid psu both leave 30 duplicate
        # rows; the shorter key wins.
        record = key_of(self.result, "persons.dta")
        measured = {tuple(row["key"]): row["duplicates"]
                    for row in record["rejected"]}
        self.assertEqual(30, measured[("hhid", "pid", "psu")])
        self.assertEqual(["hhid", "pid"], record["key"])
        self.assertIn("No key the agent measured is unique", record["note"])

    def test_the_uniqueness_row_is_yellow_and_flagged(self):
        report = assembly.unique_id_findings(self.result)
        cells = {row[0][0]: row for row in
                 assembly.unique_id_table_cells(report)}
        row = cells["persons.dta"]
        self.assertEqual(("30 FLAGGED", "yellow"), row[1])
        self.assertEqual(("hhid pid", "yellow"), row[2])
        self.assertTrue(all(cell[1] == "yellow" for cell in row[:3]))
        text = self.built["ui"].text()
        self.assertIn("persons.dta | 30 FLAGGED | hhid pid | master", text)
        markdown = (self.built["out"] / assembly.UNIQUE_ID_MD_NAME) \
            .read_text()
        self.assertIn("| persons.dta | 30 **FLAGGED** | `hhid pid` |",
                      markdown)

    def test_without_the_step_the_duplicates_stay_flagged(self):
        """Both directions: no duplicate step ran, so nothing resolves the
        duplicates, and the duplicates table says so in yellow.

        CHANGED (2026-10-29, the code drops exact copies). The reason
        said "4 dataset(s) still duplicated". The 6 duplicates of
        exact.dta are exact copies, and the code now drops them with no
        model call, so 3 datasets stay duplicated and exact.dta's row is
        green with 0 left."""
        found = self.result["duplicates"]
        self.assertEqual(dup().NOT_RUN, found["status"])
        rows, _ = dup().table_rows(found)
        persons = next(row for row in rows if row[0][0] == "persons.dta")
        self.assertEqual(("30 FLAGGED", "yellow"), persons[4])
        exact = next(row for row in rows if row[0][0] == "exact.dta")
        self.assertEqual(("0", "green"), exact[4])
        self.assertIn("3 dataset(s) still duplicated after the best key",
                      self.result["review_reason"])


class TestAKeyThatIsNotMeasuredIsNotInvented(unittest.TestCase):
    """Both directions: a dataset with no measured key keeps its status
    and says why, and a unique key the agent submitted stays."""

    def test_no_measurement_keeps_its_status(self):
        dup()
        with tempfile.TemporaryDirectory() as tmp:
            survey = df.build_four(Path(tmp))
            reader = key_tools.DatasetReader(df.stata_dir(survey))
            session = key_agent.KeySession(reader, reader.names())
            fakes.SubmitsUniverseOnly(session).run_turn("go")
            self.assertIsNone(session.best_measured_key("persons.dta"))
            record = session.unsolved_record("persons.dta", "no turn left")
        self.assertEqual(key_agent.NOT_MEASURED, record["status"])
        self.assertEqual([], record["key"])
        self.assertNotIn("chosen_by_code", record)
        self.assertIn("measured none", assembly.no_key_reason(record))

    def test_a_unique_key_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = df.build_four(Path(tmp))
            reader = key_tools.DatasetReader(df.stata_dir(survey))
            session = key_agent.KeySession(reader, reader.names())
            fakes.SubmitsUniverseOnly(session, universe={
                "persons.dta": fakes.universe_rows(
                    df.UNIVERSE["persons.dta"]
                    + [("round", "visit", "the label says survey round")])}
            ).run_turn("go")
            session.dispatch("measure_key", {"dataset": "persons.dta",
                                             "columns": ["hhid"]})
            session.dispatch("submit_key", {
                "dataset": "persons.dta",
                "columns": ["hhid", "pid", "round"], "level": "person"})
            self.assertIsNone(session.best_measured_key(
                "persons.dta", ["hhid", "pid", "round"]))
            record = session.submissions["persons.dta"]
        self.assertEqual(["hhid", "pid", "round"], record["key"])
        self.assertEqual(key_agent.UNIQUE_KEY, record["status"])
        self.assertNotIn("chosen_by_code", record)


# ---------------------------------------------------------------------------
# 2. the order of the steps and the two phases
# ---------------------------------------------------------------------------


class TestTheOrderOfTheSteps(Shared):

    def test_uniqueness_then_duplicates_then_joins_then_assembly(self):
        lines = self.built["ui"].lines
        tables = [table[0] for table in self.built["ui"].tables]
        self.assertEqual(assembly.UNIQUE_ID_COLUMNS, tables[0])
        self.assertEqual(dup().COLUMNS, tables[1])
        self.assertEqual(assembly.JOIN_COLUMNS, tables[2])
        self.assertEqual(assembly.COLUMNS, tables[3])
        order = [line for line in lines if line.startswith("step: ")]
        self.assertEqual(["step: duplicates", "step: joins",
                          "step: assembly"], order)

    def test_the_uniqueness_table_waits_for_the_joins(self):
        text = self.built["ui"].text()
        self.assertIn("exact.dta | 6 FLAGGED | hhid pid | after the "
                      "duplicate step", text)

    def test_the_joins_come_after_the_duplicate_step(self):
        turns = self.built["runner"].turns
        joins = [n for n, text in enumerate(turns)
                 if text.startswith(f"Survey {df.SURVEY}. The keys are set")]
        self.assertEqual(1, len(joins))
        said = turns[joins[0]]
        self.assertIn("What the duplicate step did:", said)
        self.assertIn("persons.dta: its best key hhid pid left 30 duplicate "
                      "row(s). The rules add_to_key resolve them. Its key is "
                      "now hhid pid round, unique in 60 row(s).", said)
        for text in turns[:joins[0]]:
            self.assertNotIn("submit_join once per U dataset", text)
        # No join was submitted before the duplicate step: each U record's
        # path holds its submit_join steps after its submit_key.
        for name in ("exact.dta", "twice.dta", "people.dta"):
            with self.subTest(dataset=name):
                path = key_of(self.result, name)["path"]
                tools = [step["tool"] for step in path]
                self.assertIn("submit_join", tools)
                self.assertLess(tools.index("submit_key"),
                                tools.index("submit_join"))
        self.assertEqual({"keys", "joins"},
                         set(self.result["agent"]["phases"]))

    def test_the_phase_of_the_keys_defers_every_join(self):
        """At e02fe3a a join submitted with the keys was measured at once.
        Now the phase of the keys answers "Not yet" and keeps no attempt,
        and the phase of the joins refuses a new key."""
        with tempfile.TemporaryDirectory() as tmp:
            survey = df.build_four(Path(tmp))
            reader = key_tools.DatasetReader(df.stata_dir(survey))
            session = key_agent.KeySession(reader, reader.names())
            session.set_context(master="persons.dta")
            fakes.SubmitsUniverseOnly(session, universe=universe()) \
                .run_turn("go")
            session.phase = key_agent.PHASE_KEYS
            said = session.dispatch("submit_join", {
                "dataset": "exact.dta", "master_columns": ["hhid", "pid"],
                "columns": ["hhid", "pid"], "reason": "the same person"})
            self.assertTrue(said.startswith("Not yet"), said)
            self.assertEqual([], session.join_attempts["exact.dta"])
            self.assertEqual([], session.path_of("exact.dta"))
            session.phase = key_agent.PHASE_JOINS
            said = session.dispatch("submit_key", {
                "dataset": "exact.dta", "columns": ["hhid", "pid"],
                "level": "person"})
            self.assertIn("submit_key refused: the keys are set", said)
            self.assertNotIn("exact.dta", session.submissions)

    def test_the_shares_and_the_caps_hold_over_both_phases(self):
        agent = self.result["agent"]
        caps = key_agent.survey_caps(4, 3)
        self.assertEqual(caps["worst_case_sends"],
                         agent["caps"]["worst_case_sends"])
        self.assertLessEqual(agent["requests"], caps["worst_case_sends"])
        for name, spent in agent["shares"].items():
            with self.subTest(dataset=name):
                self.assertLessEqual(spent["turns"],
                                     key_agent.TURNS_PER_DATASET)
        self.assertEqual(sum(s["turns"] + s["extra_turns"]
                             for s in agent["shares"].values()),
                         agent["turns"])


class TestEveryUStillNeedsAJoin(unittest.TestCase):
    """Stage B's guarantee after the split: a U dataset with no measured
    join makes the plan incomplete, and Stata does not start."""

    def test_no_join_makes_the_plan_incomplete(self):
        """CHANGED (2026-10-29, a dataset with no join is left out). The
        status was "incomplete", and Stata did not start. The three U
        datasets with no join are now left out, and Stata saves the
        master alone, after its own duplicate rules."""
        with tempfile.TemporaryDirectory() as tmp:
            built = run_four(Path(tmp), stata={}, key_options={
                "join": False})
        result = built["result"]
        self.assertEqual("assembled", result["status"], result["errors"])
        self.assertEqual({"exact.dta", "twice.dta", "people.dta"},
                         {gone["dataset"] for gone in result["no_join"]})
        self.assertEqual([], result["steps"])
        self.assertTrue(built["stata_runner"].codes)
        self.assertIn("3 dataset(s) left out with no join",
                      result["review_reason"])
        self.assertEqual(dup().STEP_DONE, result["duplicates"]["status"])


# ---------------------------------------------------------------------------
# 3. the four natures
# ---------------------------------------------------------------------------


class TestTheFourNatures(Shared):

    def test_exact_copies_are_dropped(self):
        record = found_of(self.result, "exact.dta")
        self.assertEqual(dup().RESOLVED, record["status"])
        self.assertEqual(["drop_exact"],
                         [rule["rule"] for rule in record["rules"]])
        self.assertEqual([6], [s["rows_dropped"] for s in record["steps"]])
        self.assertEqual((36, 30, 0), (record["rows"], record["rows_after"],
                                       record["duplicates_after"]))
        self.assertEqual(["hhid", "pid"], record["resolved_key"])

    def test_a_rotation_panel_adds_the_round_to_the_key(self):
        record = found_of(self.result, "persons.dta")
        self.assertEqual([{"rule": "add_to_key", "columns": ["round"],
                           "role": "visit"}], record["rules"])
        self.assertEqual([0], [s["rows_dropped"] for s in record["steps"]])
        self.assertEqual(["hhid", "pid", "round"], record["resolved_key"])
        self.assertEqual("a rotation panel", record["nature"])

    def test_the_same_person_keeps_the_most_complete_row(self):
        reader = dup().ResolvedReader(self.built["reader"], {
            "twice.dta": dup().plan_entry(found_of(self.result,
                                                   "twice.dta"))})
        kept = set(reader.frame("twice.dta")["rowid"].astype(int))
        self.assertTrue(set(df.KEPT_ROWIDS) <= kept)
        self.assertEqual(set(), {200, 101, 102, 203, 104} & kept)
        self.assertEqual(30, len(kept))

    def test_na_and_dont_know_count_as_missing(self):
        """Without the token and the code, groups 1 and 2 tie, and the
        later date keeps the other row. So the count reads them."""
        frame = self.built["reader"].frame("twice.dta")
        spec, problems, described = dup().read_missing(
            frame, self.built["reader"].value_labels("twice.dta"),
            ["na"], ["Don\u2019t know"])
        self.assertEqual([], problems)
        self.assertEqual({"educ": [98.0]}, spec["codes"])
        self.assertEqual(["NA"], spec["tokens"])
        rule = {"rule": "keep_most_complete", "missing": spec,
                "date_column": "intdate", "panel_columns": ["round"]}
        found = dup().apply_rules(frame, ["hhid", "pid"], [rule])
        self.assertTrue({100, 201} <= set(found["frame"]["rowid"]))
        blind = dict(rule, missing={"tokens": [], "codes": {}})
        found = dup().apply_rules(frame, ["hhid", "pid"], [blind])
        self.assertTrue({200, 101} <= set(found["frame"]["rowid"]))

    def test_the_later_date_breaks_a_tie(self):
        answer = json.loads(self.built["dup"].session.dispatch(
            "completeness", {"dataset": "twice.dta",
                             "missing_tokens": ["NA"],
                             "missing_labels": ["Don't know"],
                             "date_column": "intdate",
                             "reason": "test"}))
        self.assertEqual(5, answer["groups"])
        self.assertEqual(2, answer["groups_with_one_most_complete_row"])
        self.assertEqual(3, answer["groups_with_a_tie"])
        self.assertEqual(2, answer["date_column"]
                         ["tied_groups_the_later_date_breaks"])
        self.assertEqual(1, answer["date_column"]["tied_groups_still_tied"])
        self.assertEqual({"NA": 1}, answer["token_cells"])

    def test_different_people_get_dup_seq(self):
        reader = dup().ResolvedReader(self.built["reader"], {
            "people.dta": dup().plan_entry(found_of(self.result,
                                                   "people.dta"))})
        frame = reader.frame("people.dta")
        self.assertEqual(64, len(frame))
        self.assertIn(dup().DUP_SEQ, frame.columns)
        single = frame[~frame.duplicated(["hhid", "pid", "round"],
                                         keep=False)]
        self.assertEqual({1}, set(single["dup_seq"]))
        three = frame[(frame["hhid"] == 2003) & (frame["pid"] == 2)
                      & (frame["round"] == 2)]
        self.assertEqual([1, 2, 3], list(three["dup_seq"]))
        top = frame[(frame["hhid"] == 2005) & (frame["pid"] == 3)
                    & (frame["round"] == 1)]
        # The other person sits at the top of the file, so it is 1.
        self.assertEqual([1, 2], list(top["dup_seq"]))
        self.assertEqual(5003, int(top["rowid"].iloc[0]))
        self.assertFalse(frame.duplicated(
            ["hhid", "pid", "round", "dup_seq"]).any())

    def test_the_record_keeps_the_rules_the_reason_and_the_path(self):
        for name in ("persons.dta", "exact.dta", "twice.dta", "people.dta"):
            with self.subTest(dataset=name):
                record = found_of(self.result, name)
                self.assertTrue(record["reason"])
                self.assertTrue(record["nature"])
                tools = [step["tool"] for step in record["path"]]
                self.assertEqual("submit_rules", tools[-1])
                self.assertIn("duplicate_groups", tools)
                self.assertTrue(all(step["reason"]
                                    for step in record["path"]))
                resolution = key_of(self.result, name)[
                    "duplicate_resolution"]
                self.assertEqual(record["resolved_key"],
                                 resolution["resolved_key"])


class TestARotationPanelRefusesKeepMostComplete(unittest.TestCase):
    """The agent first tries keep_most_complete on the master, naming
    round as a panel column. The round varies in every group, a measured
    fact of a panel, so the rule is refused, and add_to_key is
    accepted."""

    def test_refused_then_add_to_key(self):
        script = {"persons.dta": [
            ("submit_rules", {"rules": [{"rule": "keep_most_complete",
                                         "panel_columns": ["round"]}],
                              "nature": "the same person twice",
                              "reason": "a first guess"}),
            ("submit_rules", {"rules": [{"rule": "add_to_key",
                                         "columns": ["round"]}],
                              "nature": "a rotation panel",
                              "reason": "the round varies in every group"}),
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            built = run_four(Path(tmp), script=script)
        record = found_of(built["result"], "persons.dta")
        self.assertEqual(dup().RESOLVED, record["status"])
        self.assertEqual(["add_to_key"],
                         [rule["rule"] for rule in record["rules"]])
        self.assertEqual(1, len(record["attempts"]))
        refusal = record["attempts"][0]["refusal"]
        self.assertIn("keep_most_complete is refused: round varies in 30 of "
                      "30 group(s)", refusal)
        self.assertIn("rotation panel", refusal)
        self.assertEqual(["submit_rules", "submit_rules"],
                         [step["tool"] for step in record["path"]])
        self.assertTrue(record["path"][0]["outcome"].startswith("refused"))

    def test_a_panel_column_that_does_not_vary_lets_it_through(self):
        """Both directions: on twice.dta the round is constant inside the
        groups, so keep_most_complete is accepted with the same check."""
        dataset = "twice.dta"
        with tempfile.TemporaryDirectory() as tmp:
            survey = df.build_four(Path(tmp))
            reader = key_tools.DatasetReader(df.stata_dir(survey))
            record = {"dataset": dataset, "key": ["hhid", "pid"],
                      "duplicates": 5, "duplicate_groups": 5, "rows": 35}
            session = dup().DuplicateSession(reader, [record])
            said = session.dispatch("submit_rules", {
                "dataset": dataset, "nature": "the same person twice",
                "reason": "traits agree",
                "rules": [{"rule": "keep_most_complete",
                           "panel_columns": ["round"],
                           "missing_tokens": ["NA"],
                           "missing_labels": ["Don't know"],
                           "date_column": "intdate"}]})
        self.assertTrue(said.startswith("accepted the rules of twice.dta"),
                        said)


class TestARuleSetThatLeavesDuplicatesIsRefused(unittest.TestCase):

    def test_drop_exact_alone_leaves_the_same_person_twice(self):
        script = {"twice.dta": [
            ("submit_rules", {"rules": [{"rule": "drop_exact"}],
                              "nature": "exact copies",
                              "reason": "a wrong guess"})]}
        with tempfile.TemporaryDirectory() as tmp:
            built = run_four(Path(tmp), script=script)
        record = found_of(built["result"], "twice.dta")
        # CHANGED (2026-10-29, the code leaves repeated keys out). The
        # agent's rule set is refused as before, and the step leaves
        # twice.dta unresolved. The code then leaves the 5 keys that two
        # different rows share out of the merge, with no model call, so
        # the record is resolved by the code. The refusal stays on the
        # record.
        self.assertEqual(dup().NOT_RESOLVED, record["step_status"])
        self.assertEqual(dup().RESOLVED, record["status"])
        self.assertTrue(record["by_code"])
        refusal = record["attempts"][0]["refusal"]
        self.assertIn("the resolved key hhid pid still repeats in 5 row(s) "
                      "of 5 group(s)", refusal)
        self.assertIn("Before: 35 row(s), 5 duplicate row(s) in 5 group(s)",
                      refusal)
        self.assertIn("rule 1, drop_exact, drops 0 row(s) and leaves 5 "
                      "duplicate row(s)", refusal)
        self.assertEqual([{"rule": dup().LEAVE_OUT,
                           "columns": ["hhid", "pid"]}], record["rules"])
        self.assertTrue(key_agent.resolution_of(
            key_of(built["result"], "twice.dta"))["by_code"])
        rows, notes = dup().table_rows(built["result"]["duplicates"])
        twice = next(row for row in rows if row[0][0] == "twice.dta")
        self.assertEqual(("0, 5 key(s) left out", "yellow"), twice[4])
        self.assertIn("the duplicate step accepted no rule set",
                      " ".join(notes))
        self.assertIn("5 key(s) of twice.dta left out of the merge, 10 "
                      "row(s)", built["result"]["review_reason"])
        # The other datasets are resolved all the same.
        self.assertEqual(dup().RESOLVED,
                         found_of(built["result"], "exact.dta")["status"])


# ---------------------------------------------------------------------------
# 4. the joins read the resolved keys
# ---------------------------------------------------------------------------


class TestTheJoinsUseTheResolvedKey(Shared):

    def test_the_master_key_is_the_resolved_key(self):
        self.assertEqual(["hhid", "pid", "round"], self.result["master_key"])
        self.assertEqual(["hhid", "pid"],
                         key_of(self.result, "persons.dta")["key"])

    def test_each_join_is_measured_on_the_resolved_data(self):
        joins = {k["dataset"]: k["join"] for k in self.result["keys"]
                 if k.get("join")}
        self.assertEqual((["hhid", "pid"], "m:1"),
                         (joins["exact.dta"]["columns"],
                          joins["exact.dta"]["cardinality"]))
        # 30 rows after drop_exact, not the 36 of the file.
        self.assertEqual(30, joins["exact.dta"]["measured"]["rows_b"])
        self.assertTrue(joins["exact.dta"]["measured"]["unique_b"])
        self.assertEqual(30, joins["twice.dta"]["measured"]["rows_b"])
        self.assertEqual((["hhid", "pid", "round"], "1:m"),
                         (joins["people.dta"]["master_columns"],
                          joins["people.dta"]["cardinality"]))
        self.assertTrue(joins["people.dta"]["measured"]["unique_a"])
        steps = [(s["input"], s["left_key"], s["expected"])
                 for s in self.result["steps"]]
        # CHANGED (2026-10-29, the code leaves repeated keys out). The
        # step of people.dta was 1:m: different people share hhid pid
        # round, and the merge repeated rows of the master. The key agent
        # still measures the join 1:m. The plan now leaves the 3 repeated
        # keys out of the merge, so the step is 1:1.
        self.assertEqual([("exact.dta", ["hhid", "pid"], "m:1"),
                          ("twice.dta", ["hhid", "pid"], "m:1"),
                          ("people.dta", ["hhid", "pid", "round"], "1:1")],
                         steps)
        entry = dup().entry_of(self.result, "people.dta")
        self.assertEqual({"columns": ["hhid", "pid", "round"], "keys": 3,
                          "rows": 7}, dup().left_out_of(entry))
        self.assertEqual([], self.result["no_join"])

    def test_without_the_rules_the_joins_do_not_hold(self):
        """Both directions: on the raw files, twice.dta repeats hhid pid,
        and so does the master side, so its join would be m:m. The rules
        are what make the join hold."""
        raw = key_tools.measure_link(self.built["reader"], "persons.dta",
                                     ["hhid", "pid"], "twice.dta",
                                     ["hhid", "pid"])
        self.assertEqual("m:m", raw["cardinality"])


# ---------------------------------------------------------------------------
# 5. the do-file, the guard and the Stata counts
# ---------------------------------------------------------------------------


class TestTheRulesRunInSection13(Shared):

    def text(self) -> str:
        return (self.built["out"] / assembly.DO_NAME).read_text()

    def test_each_nature_has_its_lines_in_section_13(self):
        import template_locals  # noqa: PLC0415

        text = self.text()
        section = text.split(template_locals.HEAD_13, 1)[1]
        lines = [line for line in section.splitlines()
                 if line and not line.startswith("*")]
        master = lines.index('use "`path_in_stata\'/persons.dta", clear')
        self.assertEqual('display "GLD_DUP 1 BEGIN"', lines[master + 1])
        for wanted in (
                "duplicates drop",
                "bysort hhid pid (_dup_nm _dup_hasdate intdate _dup_row): "
                "keep if _n == _N",
                "quietly replace _dup_nm = _dup_nm + 1 if !missing(educ) & "
                "!inlist(educ, 98)",
                'quietly replace _dup_nm = _dup_nm + 1 if '
                '!inlist(ustrupper(ustrtrim(occup)), "", "NA", "N/A", "-")',
                "bysort hhid pid round (_dup_row): generate long dup_seq = _n",
                "quietly duplicates report hhid pid round dup_seq"):
            with self.subTest(line=wanted):
                self.assertIn(wanted, lines)
        # A using dataset is prepared into a tempfile, then merged.
        drop = lines.index("duplicates drop")
        self.assertEqual('use "`path_in_stata\'/exact.dta", clear',
                         lines[drop - 4])
        self.assertEqual("preserve", lines[drop - 5])
        self.assertLess(drop, lines.index('save "`using1\'"'))
        self.assertLess(lines.index('save "`using1\'"'),
                        lines.index('merge m:1 hhid pid using "`using1\'"'))

    def test_the_guard_and_the_lint_accept_the_rule_lines(self):
        code, refusal = stata_run.code_to_run(self.text())
        self.assertEqual("", refusal)
        self.assertEqual([], stata_exec.lint(code))
        self.assertEqual([], dup().block_problems(code))

    def test_the_guard_refuses_anything_else(self):
        text = self.text()
        bad_inside = text.replace(
            "duplicates drop\n", "duplicates drop\nkeep if age > 30\n", 1)
        bad_outside = text.replace(
            "display \"GLD_FINAL", "duplicates drop\ndisplay \"GLD_FINAL", 1)
        no_end = text.replace(
            'display "GLD_DUP 2 LEFT " string(r(N) - r(unique_value), '
            '"%20.0f")\n', "", 1)
        helper = text.replace(
            "display \"GLD_FINAL", "generate long _dup_row = 1\ndisplay "
            "\"GLD_FINAL", 1)
        for name, bad in (("inside", bad_inside), ("outside", bad_outside),
                          ("no end", no_end), ("helper", helper)):
            with self.subTest(case=name):
                self.assertNotEqual(text, bad)
                code, refusal = stata_run.code_to_run(bad)
                self.assertEqual("", code)
                self.assertIn("the guard refuses assembly.do", refusal)

    def test_the_panel_lists_each_datasets_rules_and_the_rows_they_drop(self):
        panel = "\n".join(self.built["panels"][0])
        self.assertIn("Duplicate rules. Stata runs them right after each "
                      "dataset is loaded:", panel)
        self.assertIn("exact.dta, best key hhid pid, 6 duplicate row(s), "
                      "exact copies:", panel)
        self.assertIn("1. drop_exact: drop the rows that repeat another row "
                      "in every column; it drops 6 row(s).", panel)
        self.assertIn("twice.dta, best key hhid pid, 5 duplicate row(s), "
                      "the same person answered twice:", panel)
        self.assertIn("it drops 5 row(s)", panel)
        # CHANGED (2026-10-29, the code leaves repeated keys out): the
        # line said "with 64 row(s)". The plan leaves the 7 rows of the 3
        # repeated keys of people.dta out of its merge.
        self.assertIn("The resolved key is hhid pid round dup_seq, with 57 "
                      "row(s) and 0 duplicates.", panel)
        self.assertIn("2. leave_out_repeated: the code leaves every row of "
                      "a value of hhid pid round that two or more rows "
                      "share out of the merge; it drops 7 row(s).", panel)

    def test_the_log_markers_are_read_back(self):
        log = "\n".join([
            "GLD_DUP 2 BEGIN", "GLD_DUP 2 ROWS 36",
            "GLD_DUP 2 RULE 1 DROPPED 6", "GLD_DUP 2 AFTER 30",
            "GLD_DUP 2 LEFT 0", "  2 | 1 | 3 |", ". display x"])
        parsed = stata_run.parse_log(log)
        self.assertEqual([{"n": 2, "rules": [{"rule": 1, "dropped": 6}],
                           "rows": 36, "after": 30, "left": 0}],
                         parsed["duplicates"])

    def test_the_screen_shows_the_stata_counts_and_a_difference(self):
        plan = assembly._plan_view(self.result)
        outcome = {"duplicates": [
            {"n": 1, "rules": [{"rule": 1, "dropped": 0}], "left": 0},
            {"n": 2, "rules": [{"rule": 1, "dropped": 4}], "left": 2}]}
        rows = dup().stata_rows(plan, outcome)
        exact = next(row for row in rows if row[0][0] == "exact.dta")
        self.assertEqual(("6", "yellow"), exact[2])
        self.assertEqual(("4", "yellow"), exact[3])
        said = " ".join(dup().stata_differences(plan, outcome))
        self.assertIn("rule 1 dropped 4 row(s) in Stata and 6 in the tool's "
                      "count", said)
        self.assertIn("still repeats in 2 row(s) in Stata", said)
        persons = next(row for row in rows if row[0][0] == "persons.dta")
        self.assertEqual(("0", "green"), persons[3])


class TestAFolderNameIsNotARuleLine(unittest.TestCase):
    """The checker's case: the survey sits under a folder whose name holds
    a word of the rules. Before the fix the guard read the quoted path of
    the local server line and the use lines as rule lines outside a block,
    refused a correct assembly.do, and Stata did not run. The guard must
    accept the do-file under each folder, and still refuse each rule line
    outside its block under the same folder."""

    FOLDERS = ("duplicates", "_dup_old", "GLD_DUP")

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = {folder: run_four(Path(cls._tmp.name) / folder,
                                      stata={}, keeps=("1 3",) * 3)
                     for folder in cls.FOLDERS}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def text(self, folder: str) -> str:
        return (self.built[folder]["out"] / assembly.DO_NAME).read_text()

    def to_run(self, folder: str, text: str) -> tuple[str, str]:
        """The guard with the folders assembly.run gives it: the resolved
        Data/Stata folder and the durable prep folder."""
        built = self.built[folder]
        return stata_run.code_to_run(
            text, stata_dir=built["stata"].resolve(),
            prep_dir=stata_run.durable_save_dir(built["survey"]).parent)

    def test_the_folder_is_in_the_do_file(self):
        for folder in self.FOLDERS:
            with self.subTest(folder=folder):
                self.assertIn(f"/{folder}\"", self.text(folder))

    def test_the_guard_accepts_the_do_file_and_stata_runs(self):
        for folder in self.FOLDERS:
            with self.subTest(folder=folder):
                code, refusal = self.to_run(folder, self.text(folder))
                self.assertEqual("", refusal)
                self.assertIn('display "GLD_DUP 2 BEGIN"', code)
                self.assertEqual([], dup().block_problems(code))
                result = self.built[folder]["result"]
                self.assertEqual("assembled", result["status"])
                for run in ("check_run", "final_run"):
                    self.assertEqual("", result["stata"][run]["refused"])
                    self.assertTrue(result["stata"][run]["ok"])

    def test_a_dataset_name_with_a_rule_word_is_accepted(self):
        text = self.text("duplicates")
        for name in ("duplicates.dta", "_dup_x.dta", "GLD_DUP.dta"):
            with self.subTest(name=name):
                renamed = text.replace("/exact.dta\"", f"/{name}\"")
                self.assertNotEqual(text, renamed)
                code, refusal = self.to_run("duplicates", renamed)
                self.assertEqual("", refusal)
                self.assertNotEqual("", code)

    def test_each_rule_line_outside_its_block_is_still_refused(self):
        final = 'display "GLD_FINAL'
        for folder in self.FOLDERS:
            text = self.text(folder)
            cases = {
                "duplicates drop": text.replace(
                    final, "duplicates drop\n" + final, 1),
                "capture duplicates drop": text.replace(
                    final, "capture duplicates drop hhid, force\n" + final,
                    1),
                "dup_seq": text.replace(
                    final, "generate dup_seq = 1\n" + final, 1),
                "helper": text.replace(
                    final, "generate long _dup_row = 1\n" + final, 1),
                "GLD_DUP display": text.replace(
                    final, 'display "GLD_DUP 2 LEFT 0"\n' + final, 1),
                "GLD_DUP noisily di": text.replace(
                    final, 'noisily di "GLD_DUP 2 RULE 1 DROPPED 0"\n'
                    + final, 1),
                "inside": text.replace(
                    "duplicates drop\n", "duplicates drop\nkeep if age > "
                    "30\n", 1),
                "no end": text.replace(
                    'display "GLD_DUP 2 LEFT " string(r(N) - '
                    'r(unique_value), "%20.0f")\n', "", 1),
            }
            for name, bad in cases.items():
                with self.subTest(folder=folder, case=name):
                    self.assertNotEqual(text, bad)
                    code, refusal = self.to_run(folder, bad)
                    self.assertEqual("", code)
                    self.assertIn("the guard refuses assembly.do", refusal)


# Names outside ASCII that real Stata 19 accepts as variable names (a probe
# with generate): a letter with a tilde (año), the same word with a
# combining tilde (NFD), Thai and Hindi words with a combining vowel sign,
# Greek, Cyrillic and Japanese words, and an underscore first.
UNICODE_NAMES = ("año", "año", df.PROVINCE, "आयु",
                 "έτος", "год",
                 "年齢", "_ñ2")
# Names Stata refuses or that hold Stata syntax: an ASCII digit first, a
# Devanagari digit first, a combining mark first, and ASCII operators,
# brackets or quotes inside.
NOT_NAMES = ("1año", "१x", "̃ano", "año-1", "año)",
             'año"', "año|1", "año`x'")


def rule_block(names: list[str], text: str = "") -> str:
    """A duplicate rule block with ``names`` in every name slot. ``text``
    names the text column of the text test (the first name if empty)."""
    key = " ".join(names)
    first = names[0]
    text = text or first
    return "\n".join([
        'display "GLD_DUP 1 BEGIN"',
        'display "GLD_DUP 1 ROWS " string(_N, "%20.0f")',
        "local gld_rows = _N",
        f"duplicates drop {key}, force",
        "generate long _dup_row = _n",
        "generate long _dup_nm = 0",
        f"quietly replace _dup_nm = _dup_nm + 1 if !missing({first}) & "
        f"!inlist({first}, 98)",
        f"quietly replace _dup_nm = _dup_nm + 1 if !inlist(ustrupper("
        f'ustrtrim({text})), "", "NA")',
        f"generate byte _dup_hasdate = !missing({first})",
        f"bysort {key} (_dup_nm _dup_hasdate {first} _dup_row): keep if "
        "_n == _N",
        "drop _dup_nm _dup_hasdate",
        f"bysort {key} (_dup_row): generate long dup_seq = _n",
        'display "GLD_DUP 1 RULE 1 DROPPED " string(`gld_rows\' - _N, '
        '"%20.0f")',
        "sort _dup_row",
        "drop _dup_row",
        'display "GLD_DUP 1 AFTER " string(_N, "%20.0f")',
        f"quietly duplicates report {key} dup_seq",
        'display "GLD_DUP 1 LEFT " string(r(N) - r(unique_value), '
        '"%20.0f")',
    ]) + "\n"


class TestAUnicodeNameIsAName(unittest.TestCase):
    """The checker's case: twice.dta has a column named año, and one named
    with the Thai word for province, whose vowel sign is a combining mark.
    Stata 14 and later accept both names. keep_most_complete writes a count
    line for every column, so both names reach the rule block. Before the
    fix the guard read a name as ASCII only, refused the whole do-file,
    and Stata did not run. The guard must accept the do-file, and still
    refuse each line that is not a rule line."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_four(Path(cls._tmp.name), stata={},
                             keeps=("1 3",) * 3, unicode=True)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def text(self) -> str:
        return (self.built["out"] / assembly.DO_NAME).read_text(
            encoding="utf-8")

    def to_run(self, text: str) -> tuple[str, str]:
        """The guard with the folders assembly.run gives it."""
        return stata_run.code_to_run(
            text, stata_dir=self.built["stata"].resolve(),
            prep_dir=stata_run.durable_save_dir(self.built["survey"]).parent)

    def count_line(self, name: str) -> str:
        return f"quietly replace _dup_nm = _dup_nm + 1 if !missing({name})"

    def test_each_name_has_its_count_line(self):
        lines = self.text().splitlines()
        for name in (df.YEAR, df.PROVINCE):
            with self.subTest(name=name):
                self.assertIn(self.count_line(name), lines)

    def test_the_tool_counts_the_columns(self):
        # Rowid 204 has no año, so group 5 has one most complete row. With
        # every column complete there, it would be a tie (2 and 3).
        found = [json.loads(answer) for answer in self.built["dup"].answers
                 if '"groups_with_one_most_complete_row"' in answer]
        self.assertEqual(1, len(found))
        self.assertEqual(3, found[0]["groups_with_one_most_complete_row"])
        self.assertEqual(2, found[0]["groups_with_a_tie"])
        self.assertEqual(5, found[0]["rows_the_rule_would_drop"])

    def test_the_guard_and_the_lint_accept_the_do_file(self):
        code, refusal = self.to_run(self.text())
        self.assertEqual("", refusal)
        self.assertEqual([], dup().block_problems(code))
        self.assertEqual([], stata_exec.lint(code))
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        for run in ("check_run", "final_run"):
            with self.subTest(run=run):
                self.assertEqual("", self.result["stata"][run]["refused"])
                self.assertTrue(self.result["stata"][run]["ok"])

    def test_a_line_that_is_not_a_rule_line_is_still_refused(self):
        text = self.text()
        year = self.count_line(df.YEAR)
        final = 'display "GLD_FINAL'
        cases = {
            "drop inside": text.replace(
                year + "\n", f"{year}\ndrop if {df.YEAR} > 5\n", 1),
            "replace inside": text.replace(
                year + "\n", f"{year}\nreplace {df.PROVINCE} = 1\n", 1),
            "or inside the test": text.replace(
                year + "\n", f"{year} | 1\n", 1),
            "a digit first": text.replace(
                year + "\n", self.count_line("1" + df.YEAR) + "\n", 1),
            "an operator inside the name": text.replace(
                year + "\n", self.count_line(df.YEAR + "-1") + "\n", 1),
            "a rule line outside": text.replace(
                final, f"duplicates drop {df.YEAR}, force\n" + final, 1),
        }
        for name, bad in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(text, bad)
                code, refusal = self.to_run(bad)
                self.assertEqual("", code)
                self.assertIn("the guard refuses assembly.do", refusal)

    def test_each_name_stata_accepts_is_accepted_in_every_slot(self):
        for name in UNICODE_NAMES:
            with self.subTest(name=name):
                self.assertEqual([], dup().block_problems(
                    rule_block([name, "hhid"])))
                self.assertEqual([], dup().block_problems(
                    rule_block(["hhid", name])))

    def test_a_name_stata_refuses_or_that_holds_syntax_is_refused(self):
        self.assertEqual([], dup().block_problems(rule_block(["hhid"])))
        for name in NOT_NAMES:
            with self.subTest(name=name):
                problems = dup().block_problems(rule_block([name, "hhid"]))
                self.assertTrue(problems)
                self.assertTrue(all("not one of the rule lines" in problem
                                    for problem in problems), problems)


# ---------------------------------------------------------------------------
# 6. the screen and the reports
# ---------------------------------------------------------------------------


class TestTheDuplicatesTableAndTheReports(Shared):

    def test_the_table_after_the_uniqueness_table(self):
        columns, rows, _, _ = self.built["ui"].tables[1]
        self.assertEqual(["dataset", "duplicate rows", "nature", "rules",
                          "duplicates left", "note"], columns)
        cells = {row[0][0]: [cell[0] for cell in row] for row in rows}
        self.assertEqual(["twice.dta", "5", "the same person answered twice",
                          "1. keep_most_complete, tie: later intdate (-5)",
                          "0", "[4]"], cells["twice.dta"])
        self.assertTrue(all(cell[1] == "green" for row in rows
                            for cell in row))
        title, notes = self.built["ui"].notes[0]
        self.assertEqual("Notes (4)", title)
        self.assertIn("twice.dta: the person traits agree", notes[3])

    def test_the_reports_in_the_prep_folder(self):
        out = self.built["out"]
        blob = json.loads((out / "duplicate-resolution.json").read_text())
        self.assertEqual(dup().STEP_DONE, blob["status"])
        self.assertEqual(4, len(blob["datasets"]))
        text = (out / "duplicate-resolution.md").read_text()
        self.assertIn("# Duplicate resolution", text)
        self.assertIn("| `people.dta` | 4 | different people share the key "
                      "| 1. add_sequence dup_seq | 0 |", text)
        self.assertIn("- Resolved key: `hhid pid round`, 60 row(s), 0 "
                      "duplicate row(s).", text)
        plan = json.loads((out / assembly.JSON_NAME).read_text())
        self.assertEqual(["persons.dta", "exact.dta", "twice.dta",
                          "people.dta"],
                         [e["dataset"] for e in plan["duplicate_rules"]])
        self.assertEqual([1, 2, 3, 4],
                         [e["n"] for e in plan["duplicate_rules"]])
        self.assertIn("duplicate-resolution.md", assembly.OUTPUT_NAMES)


class TestTheBoundary(Shared):
    """No sentinel reaches a prompt, a tool answer, a report or a panel."""

    def test_no_sentinel_anywhere(self):
        texts = {
            "key prompts": "\n".join(self.built["runner"].turns),
            "key answers": "\n".join(self.built["runner"].answers),
            "duplicate prompts": "\n".join(self.built["dup"].turns),
            "duplicate answers": "\n".join(self.built["dup"].answers),
            "panels": "\n".join("\n".join(p) for p in self.built["panels"]),
            "screen": self.built["screen"] + self.built["ui"].text(),
            "result": json.dumps(self.result, default=str),
        }
        for path in sorted(self.built["out"].rglob("*")):
            if path.is_file() and path.suffix in (".json", ".md", ".do"):
                texts[path.name] = path.read_text()
        self.assertIn("duplicate-resolution.md", texts)
        # The scripted agent called describe_dataset and value_shapes:
        # their answers are in the duplicate answers.
        self.assertIn("describe_dataset: twice.dta",
                      texts["duplicate answers"])
        for where, text in texts.items():
            for sentinel in SENTINELS:
                with self.subTest(where=where, sentinel=sentinel):
                    self.assertNotIn(sentinel, text)

    def test_value_shapes_masks_the_values(self):
        session = self.built["dup"].session
        said = session.dispatch("value_shapes", {"dataset": "twice.dta",
                                                 "columns": ["remark",
                                                             "occup"]})
        self.assertIn("value_shapes: twice.dta", said)
        for sentinel in SENTINELS + ("farmer", "teacher"):
            self.assertNotIn(sentinel, said)


class TestNoDriveLetter(unittest.TestCase):
    """The prep folder may sit on a drive alias while prep runs. No file,
    no panel and no screen line names it."""

    def test_every_path_is_durable(self):
        from short_paths import shown_as  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            durable = root / df.SURVEY / "Work" / "harmonization-prep"
            durable.mkdir(parents=True)
            alias = root / "Y"
            os.symlink(durable, alias)
            with shown_as(alias, durable):
                built = run_four(root, stata={}, keeps=("1 3",) * 3,
                                 out=alias)
            texts = {"panels": "\n".join("\n".join(p)
                                         for p in built["panels"]),
                     "screen": built["screen"] + built["ui"].text()}
            for path in sorted(durable.rglob("*")):
                if path.is_file() and path.suffix in (".json", ".md", ".do"):
                    texts[path.name] = path.read_text()
            self.assertIn("duplicate-resolution.json", texts)
            for where, text in texts.items():
                with self.subTest(where=where):
                    self.assertNotIn(alias.as_posix() + "/", text)
                    self.assertIsNone(DRIVE.search(text))


# ---------------------------------------------------------------------------
# 7. the consent
# ---------------------------------------------------------------------------


class TestTheStepAsksFirst(unittest.TestCase):

    def test_the_plan_of_the_question(self):
        import run_harmonization_prep as prep  # noqa: PLC0415

        lines = ["the lines"]
        self.assertEqual("skip", prep.duplicate_plan(
            enabled=False, explicit=False, backend="wb_gateway",
            lines=lines)[0])
        self.assertEqual("skip", prep.duplicate_plan(
            enabled=True, explicit=False, backend=None, lines=lines)[0])
        self.assertEqual(("ask", lines, ""), prep.duplicate_plan(
            enabled=True, explicit=False, backend="wb_gateway",
            lines=lines))
        self.assertEqual("run", prep.duplicate_plan(
            enabled=True, explicit=True, backend="wb_gateway",
            lines=lines)[0])

    def callback_answer(self, flag, typed=None):
        """What the pipeline's question gives for one flag: the runner or
        None, the skip reason, and the questions asked."""
        import argparse  # noqa: PLC0415

        import run_harmonization_prep as prep  # noqa: PLC0415

        asked = []

        def ask_to(action, lines, title):
            asked.append((title, list(lines)))
            return typed == "yes"

        built = []
        with tempfile.TemporaryDirectory() as tmp:
            survey = df.build_four(Path(tmp))
            reader = key_tools.DatasetReader(df.stata_dir(survey))
            session = dup().DuplicateSession(reader, [
                {"dataset": "exact.dta", "key": ["hhid", "pid"],
                 "duplicates": 6}])
            with mock.patch.object(prep, "ask_to", ask_to), \
                    mock.patch.object(dup(), "build_runner",
                                      lambda *a: built.append(a) or "runner"), \
                    contextlib.redirect_stdout(io.StringIO()):
                answer = prep.duplicate_callback(
                    assembly, argparse.Namespace(duplicates_live=flag),
                    "wb_gateway")(session)
        return answer, session.skip_reason, asked, built

    def test_the_pipeline_question_in_each_case(self):
        answer, why, asked, built = self.callback_answer(False)
        self.assertEqual((None, [], []), (answer, asked, built))
        self.assertIn("--no-duplicates was given", why)
        answer, why, asked, built = self.callback_answer(None, "no")
        self.assertIsNone(answer)
        self.assertEqual("billable model calls: duplicates", asked[0][0])
        self.assertIn("not confirmed", why)
        self.assertEqual([], built)
        answer, why, asked, built = self.callback_answer(None, "yes")
        self.assertEqual("runner", answer)
        self.assertEqual("company", built[0][0])
        answer, why, asked, built = self.callback_answer(True)
        self.assertEqual(("runner", []), (answer, asked))

    def test_the_board_row(self):
        import run_harmonization_prep as prep  # noqa: PLC0415

        self.assertIsNone(prep.duplicates_row({"duplicates": {
            "datasets": []}}))
        done = {"duplicates": {"datasets": [
            {"dataset": "exact.dta", "status": "resolved",
             "rules": [{"rule": "drop_exact"}]}]}}
        self.assertEqual(("ok", "1 dataset(s) with duplicates; 1 resolved "
                                "by rules: exact.dta drop_exact"),
                         prep.duplicates_row(done))
        left = {"duplicates": {"stop_reason": "the model call failed",
                               "datasets": [
                                   {"dataset": "twice.dta",
                                    "status": "not_resolved", "rules": []}]}}
        self.assertEqual(("review", "1 dataset(s) with duplicates; 0 "
                                    "resolved by rules; the model call "
                                    "failed"),
                         prep.duplicates_row(left))

    def test_the_flags_parse(self):
        import run_harmonization_prep as prep  # noqa: PLC0415

        seen = {}

        def capture(args, survey, out_root, durable):
            seen["duplicates_live"] = args.duplicates_live
            return 0

        for flag, wanted in (("--duplicates-live", True),
                             ("--no-duplicates", False), (None, None)):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() \
                    as tmp, mock.patch.object(prep, "_run_prep", capture):
                argv = [tmp, "--no-install"] + ([flag] if flag else [])
                prep.main(argv)
                self.assertEqual(wanted, seen["duplicates_live"])

    def test_the_consent_states_the_worst_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = df.build_four(Path(tmp))
            reader = key_tools.DatasetReader(df.stata_dir(survey))
            records = [{"dataset": "persons.dta", "key": ["hhid", "pid"],
                        "duplicates": 30},
                       {"dataset": "exact.dta", "key": ["hhid", "pid"],
                        "duplicates": 6},
                       {"dataset": "hh.dta", "key": ["hhid"],
                        "duplicates": 0}]
            session = dup().DuplicateSession(reader, records)
            lines = "\n".join(dup().consent_lines(session, "wb_gateway"))
        self.assertEqual(["persons.dta", "exact.dta"], session.targets)
        self.assertIn("BILLABLE", lines)
        self.assertIn(f"The worst case is "
                      f"{(dup().REQUESTS_PER_DATASET + 24) * 2} sends", lines)
        self.assertIn("No data value is sent", lines)
        import readiness_chat  # noqa: PLC0415

        readiness_chat.assert_no_gated_tools(dup().TOOL_SCHEMAS)

    def test_a_no_sends_nothing_and_keeps_the_flags(self):
        asked = []

        def declined(session):
            asked.append(list(session.targets))
            return None

        with tempfile.TemporaryDirectory() as tmp:
            built = run_four(Path(tmp), duplicates=declined)
        result = built["result"]
        self.assertEqual([["exact.dta", "people.dta", "persons.dta",
                           "twice.dta"]], asked)
        self.assertEqual(dup().DECLINED, result["duplicates"]["status"])
        # CHANGED (2026-10-29, the code drops exact copies and leaves
        # repeated keys out). Every record was DECLINED, and the plan held
        # no duplicate rule. The code now drops the exact copies of
        # exact.dta with no model call. The master still repeats its key,
        # so the step leaves no row of the other datasets out, and they
        # stay DECLINED. twice.dta joins hhid pid 1:m, from exact.dta, so
        # the plan leaves its 5 repeated keys out of that merge.
        statuses = {r["dataset"]: r["status"]
                    for r in result["duplicates"]["datasets"]}
        self.assertEqual({"exact.dta": dup().RESOLVED,
                          "people.dta": dup().DECLINED,
                          "persons.dta": dup().DECLINED,
                          "twice.dta": dup().DECLINED}, statuses)
        self.assertEqual(
            [("exact.dta", [{"rule": "drop_exact"}], True),
             ("twice.dta", [{"rule": dup().LEAVE_OUT,
                             "columns": ["hhid", "pid"]}], True)],
            [(entry["dataset"], entry["rules"], entry["by_code"])
             for entry in result["duplicate_rules"]])
        self.assertIn("the duplicate step was not confirmed",
                      built["ui"].text())


# ---------------------------------------------------------------------------
# 8. the prep chat
# ---------------------------------------------------------------------------


class TestThePrepChat(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.built = run_four(Path(self._tmp.name))
        import prep_tools  # noqa: PLC0415

        self.tools = prep_tools.PrepTools(
            self.built["survey"], prep_dir=self.built["out"],
            stata_dir=self.built["stata"])

    def tearDown(self):
        self._tmp.cleanup()

    def plan(self) -> dict:
        return json.loads((self.built["out"] / assembly.JSON_NAME)
                          .read_text())

    def test_read_duplicate_rules(self):
        said = self.tools.dispatch("read_duplicate_rules",
                                   {"dataset": "twice.dta"})
        self.assertIn('"nature": "the same person answered twice"', said)
        self.assertIn("keep_most_complete: keep the row with the most "
                      "non-missing values in each group", said)
        for sentinel in SENTINELS:
            self.assertNotIn(sentinel, said)

    def test_the_chat_measures_after_the_rules(self):
        said = json.loads(self.tools.dispatch("measure_key", {
            "dataset": "exact.dta", "columns": ["hhid", "pid"]}))
        self.assertTrue(said["unique"])
        self.assertEqual(30, said["rows"])

    def test_a_typed_no_changes_nothing(self):
        before = (self.built["out"] / assembly.JSON_NAME).read_text()
        with mock.patch("ui.ask", lambda prompt: "no"), \
                contextlib.redirect_stdout(io.StringIO()):
            said = self.tools.dispatch("set_duplicate_rules", {
                "dataset": "twice.dta",
                "rules": [{"rule": "keep_most_complete",
                           "panel_columns": ["round"]}],
                "nature": "the same person twice",
                "reason": "the person's own rule"})
        self.assertIn("did not confirm", said)
        self.assertEqual(before, (self.built["out"] / assembly.JSON_NAME)
                         .read_text())

    def test_a_rule_set_that_leaves_duplicates_is_refused_first(self):
        asked = []
        with mock.patch("ui.ask", lambda prompt: asked.append(prompt)
                        or "yes"), contextlib.redirect_stdout(io.StringIO()):
            said = self.tools.dispatch("set_duplicate_rules", {
                "dataset": "twice.dta", "rules": [{"rule": "drop_exact"}]})
        self.assertIn("refused: the resolved key hhid pid still repeats in "
                      "5 row(s)", said)
        self.assertEqual([], asked)

    def test_a_rule_that_breaks_a_join_is_refused_first(self):
        """add_sequence resolves twice.dta on its own, but the plan joins
        it m:1 on hhid pid, which it then repeats: the plan after the rule
        makes the join m:m, so the change is refused before a question."""
        asked = []
        with mock.patch("ui.ask", lambda prompt: asked.append(prompt)
                        or "yes"), contextlib.redirect_stdout(io.StringIO()):
            said = self.tools.dispatch("set_duplicate_rules", {
                "dataset": "twice.dta", "rules": [{"rule": "add_sequence"}]})
        self.assertIn("the plan after them makes a join m:m", said)
        self.assertEqual([], asked)

    def test_a_typed_yes_changes_the_rules_and_the_reports(self):
        with mock.patch("ui.ask", lambda prompt: "yes"), \
                contextlib.redirect_stdout(io.StringIO()):
            said = self.tools.dispatch("set_duplicate_rules", {
                "dataset": "twice.dta",
                "rules": [{"rule": "keep_most_complete",
                           "panel_columns": ["round"]}],
                "nature": "the same person twice",
                "reason": "the person keeps the most complete row, with no "
                          "date"})
        self.assertTrue(said.startswith("set: the duplicate rules of "
                                        "twice.dta are keep_most_complete"),
                        said)
        plan = self.plan()
        entry = next(e for e in plan["duplicate_rules"]
                     if e["dataset"] == "twice.dta")
        self.assertEqual("", entry["rules"][0]["date_column"])
        record = next(r for r in plan["duplicates"]["datasets"]
                      if r["dataset"] == "twice.dta")
        self.assertEqual("person via chat", record["set_by"])
        self.assertIn("with no date", (self.built["out"]
                                       / "duplicate-resolution.md")
                      .read_text())
        said = self.tools.dispatch("read_assembly_plan", {})
        self.assertIn('"assembly_do_matches_the_plan": false', said)


# ---------------------------------------------------------------------------
# 9. real Stata
# ---------------------------------------------------------------------------


@needs_stata
class TestTheFourNaturesInRealStata(unittest.TestCase):
    """The four natures end to end in real Stata: the check run, the keep
    rules, the final run and the save. Stata's counts of each rule match
    the tool's counts, and assembled.dta is unique on the resolved key."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_four(Path(cls._tmp.name), stata="real",
                             keeps=("1 3", "1 3", "1 3"))
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_it_ran_and_saved(self):
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        self.assertTrue(Path(self.result["saved"]).is_file())

    def test_the_stata_counts_match_the_tools_counts(self):
        plan = assembly._plan_view(self.result)
        for run in ("check_run", "final_run"):
            outcome = self.result["stata"][run]
            for entry in plan["duplicate_rules"]:
                with self.subTest(run=run, dataset=entry["dataset"]):
                    counts = dup().stata_counts(outcome, entry["n"])
                    self.assertEqual(entry["rows"], counts["rows"])
                    self.assertEqual(entry["rows_after"], counts["after"])
                    self.assertEqual(0, counts["left"])
                    self.assertEqual(
                        [step["rows_dropped"] for step in entry["steps"]],
                        [rule["dropped"] for rule in counts["rules"]])
            self.assertEqual([], dup().stata_differences(plan, outcome))

    def test_assembled_is_unique_on_each_resolved_key(self):
        """CHANGED (2026-10-29, the code leaves repeated keys out). The
        file held 64 rows: different people share hhid pid round in
        people.dta, and its 1:m merge repeated 4 rows of the master. The
        plan now leaves those keys out of the merge, so the file holds the
        60 rows of the master, each once. The people.dta columns of the
        3 keys stay empty."""
        frame, _ = key_tools._read_dta(Path(self.result["saved"]))
        self.assertEqual(60, len(frame))
        self.assertFalse(frame.duplicated(["hhid", "pid", "round"]).any())
        self.assertFalse(frame.duplicated(
            ["hhid", "pid", "round", "dup_seq"]).any())
        for entry in self.result["duplicate_rules"]:
            with self.subTest(dataset=entry["dataset"]):
                self.assertTrue(set(entry["resolved_key"])
                                <= set(frame.columns))
        # The rows keep_most_complete kept in Stata are the tool's.
        kept = set(frame["rowid"].dropna().astype(int))
        self.assertTrue(set(df.KEPT_ROWIDS) <= kept)
        self.assertEqual(set(), {200, 101, 102, 203, 104} & kept)
        for hhid, pid, rnd in df.PEOPLE_GROUPS:
            with self.subTest(key=(hhid, pid, rnd)):
                row = frame[(frame["hhid"] == hhid) & (frame["pid"] == pid)
                            & (frame["round"] == rnd)]
                self.assertEqual(1, len(row))
                self.assertTrue(row["dup_seq"].isna().all())
                self.assertTrue(row["job"].isna().all()
                                or (row["job"] == "").all())

    def test_the_screen_showed_the_stata_counts(self):
        text = self.built["ui"].text()
        self.assertIn("exact.dta | 1. drop_exact | 6 | 6 | 0", text)
        self.assertIn("twice.dta | 1. keep_most_complete, tie: later intdate "
                      "| 5 | 5 | 0", text)


@needs_stata
class TestAUnicodeNameInRealStata(unittest.TestCase):
    """The survey of TestAUnicodeNameIsAName end to end in real Stata. The
    guard lets the do-file through, Stata runs the count lines of año and
    of the Thai name, and its counts match the tool's counts. Row 104 stays
    and row 204 goes: only the count line of año tells them apart."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_four(Path(cls._tmp.name), stata="real",
                             keeps=("1 3",) * 3, unicode=True)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_it_ran_and_saved(self):
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        for run in ("check_run", "final_run"):
            with self.subTest(run=run):
                self.assertEqual("", self.result["stata"][run]["refused"])
                self.assertTrue(self.result["stata"][run]["ok"])
        self.assertTrue(Path(self.result["saved"]).is_file())

    def test_the_stata_counts_match_and_nothing_is_left(self):
        plan = assembly._plan_view(self.result)
        self.assertEqual(4, len(plan["duplicate_rules"]))
        for run in ("check_run", "final_run"):
            outcome = self.result["stata"][run]
            for entry in plan["duplicate_rules"]:
                with self.subTest(run=run, dataset=entry["dataset"]):
                    counts = dup().stata_counts(outcome, entry["n"])
                    self.assertEqual(entry["rows"], counts["rows"])
                    self.assertEqual(entry["rows_after"], counts["after"])
                    self.assertEqual(0, counts["left"])
                    self.assertEqual(
                        [step["rows_dropped"] for step in entry["steps"]],
                        [rule["dropped"] for rule in counts["rules"]])
            self.assertEqual([], dup().stata_differences(plan, outcome))

    def test_stata_kept_the_rows_the_columns_decide(self):
        # CHANGED (2026-10-29, the code leaves repeated keys out): 64
        # rows, of which 4 repeated the master. The plan leaves the
        # repeated keys of people.dta out, so the file holds the 60 rows
        # of the master.
        frame, _ = key_tools._read_dta(Path(self.result["saved"]))
        self.assertEqual(60, len(frame))
        self.assertFalse(frame.duplicated(["hhid", "pid", "round"]).any())
        self.assertTrue({df.YEAR, df.PROVINCE} <= set(frame.columns))
        self.assertFalse(frame.duplicated(
            ["hhid", "pid", "round", "dup_seq"]).any())
        kept = set(frame["rowid"].dropna().astype(int))
        self.assertTrue(set(df.KEPT_ROWIDS_UNICODE) <= kept)
        self.assertEqual(set(), {200, 101, 102, 203, 204} & kept)


# ---------------------------------------------------------------------------
# 10. the storage type decides which column holds text
# ---------------------------------------------------------------------------


class TestTheStorageTypeDecidesText(unittest.TestCase):
    """The checker's case: real GLD data is compressed, so a whole number
    sits in a byte, an int or a long column, and such a column holds
    missing values. pyreadstat then gives it the pandas object type, the
    type a text column gets. Before the fix the step read the pandas type,
    so it wrote a string count line for a numeric column, refused the date
    tie-break and missed a Don't know code."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_two(Path(cls._tmp.name), stata={})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def text(self) -> str:
        return (self.built["out"] / assembly.DO_NAME).read_text(
            encoding="utf-8")

    def test_the_file_holds_the_compressed_types_the_test_needs(self):
        """The fixture itself: age, educ, intdate and wage are byte, int
        or long columns that hold a missing value, and pandas gives every
        one of them the object type."""
        reader = self.built["reader"]
        frame = reader.frame("answers.dta")
        for column, storage in (("age", "byte"), ("educ", "byte"),
                                ("intdate", "long"), ("wage", "long")):
            with self.subTest(column=column):
                self.assertEqual(storage,
                                 reader.storage_type("answers.dta", column))
                self.assertTrue(frame[column].isna().any())
                self.assertTrue(key_tools._is_text(frame[column]))

    def test_only_the_string_column_counts_as_text(self):
        reader = self.built["reader"]
        self.assertEqual(["occup"],
                         dup().text_columns(reader, "answers.dta"))
        self.assertTrue(dup().is_text_column(reader, "answers.dta", "occup"))
        self.assertFalse(dup().is_text_column(reader, "answers.dta",
                                              "intdate"))
        self.assertIsNone(dup().storage_is_text("object"))
        self.assertTrue(dup().storage_is_text("strL"))
        self.assertFalse(dup().storage_is_text("byte"))

    def test_the_do_file_counts_a_numeric_column_as_a_number(self):
        lines = self.text().splitlines()
        for column in ("age", "educ", "intdate", "wage", "rowid"):
            with self.subTest(column=column):
                self.assertNotIn(f"ustrtrim({column})", self.text())
        self.assertIn("quietly replace _dup_nm = _dup_nm + 1 if "
                      "!missing(intdate)", lines)
        self.assertIn("quietly replace _dup_nm = _dup_nm + 1 if "
                      "!missing(educ) & !inlist(educ, 98)", lines)
        self.assertIn('quietly replace _dup_nm = _dup_nm + 1 if '
                      '!inlist(ustrupper(ustrtrim(occup)), "", "NA", '
                      '"N/A", "-")', lines)

    def test_the_tie_break_date_of_a_long_column_is_accepted(self):
        record = found_of(self.result, "answers.dta")
        self.assertEqual(dup().RESOLVED, record["status"])
        self.assertEqual([], record["attempts"])
        rule = record["rules"][0]
        self.assertEqual("keep_most_complete", rule["rule"])
        self.assertEqual("intdate", rule["date_column"])
        self.assertEqual({"educ": [98.0]}, rule["missing"]["codes"])
        self.assertEqual(["occup"], rule["missing"]["text"])
        answer = next(a for a in self.built["dup"].answers
                      if '"tied_groups_the_later_date_breaks"' in a)
        self.assertEqual(1, json.loads(answer)["date_column"][
            "tied_groups_the_later_date_breaks"])

    def test_the_rule_keeps_the_row_each_reason_names(self):
        """The four groups in memory: the Don't know code, the NA text,
        the later date and the most complete row each keep one row."""
        found = dup().apply_rules(
            self.built["reader"].frame("answers.dta"), ["hhid", "pid"],
            found_of(self.result, "answers.dta")["rules"])
        self.assertEqual("", found["refused"])
        kept = sorted(int(v) for v in found["frame"]["rowid"])
        # The four groups, and the eight persons with one row.
        self.assertEqual(sorted(set(df.CMP_KEPT) | set(range(104, 112))),
                         kept)
        self.assertEqual(set(), {200, 101, 102, 103} & set(kept))

    def test_a_dont_know_code_of_a_byte_column_is_found(self):
        """Both directions: the label search finds the code in a byte
        column that holds a missing value, and it refuses a label no
        numeric column carries."""
        session = dup().DuplicateSession(self.built["reader"],
                                         self.result["keys"])
        frame = self.built["reader"].frame("answers.dta")
        text = session.text_columns("answers.dta")
        spec, problems, described = dup().read_missing(
            frame, self.built["reader"].value_labels("answers.dta"),
            ["NA"], ["Don't know"], None, text)
        self.assertEqual([], problems)
        self.assertEqual({"educ": [98.0]}, spec["codes"])
        self.assertEqual([{"column": "educ", "code": "98"}],
                         described[0]["codes"])
        _, refused, _ = dup().read_missing(
            frame, self.built["reader"].value_labels("answers.dta"),
            None, ["Refused"], None, text)
        self.assertEqual(["no value label of a numeric column reads "
                          "'Refused'"], refused)

    def test_the_guard_and_the_lint_accept_the_do_file(self):
        code, refusal = stata_run.code_to_run(
            self.text(), stata_dir=self.built["stata"].resolve(),
            prep_dir=stata_run.durable_save_dir(self.built["survey"]).parent)
        self.assertEqual("", refusal)
        self.assertEqual([], dup().block_problems(code))
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        self.assertEqual(["answers.dta"],
                         [entry["dataset"] for entry
                          in self.result["duplicate_rules"]])

    def test_no_data_value_leaves_the_laptop(self):
        answers = "\n".join(self.built["dup"].answers
                            + self.built["dup"].turns)
        for sentinel in SENTINELS:
            with self.subTest(sentinel=sentinel):
                self.assertNotIn(sentinel, answers)
                self.assertNotIn(sentinel, self.built["ui"].text())
                self.assertNotIn(sentinel, self.text())


@needs_stata
class TestTheCompressedTypesInRealStata(unittest.TestCase):
    """The compressed survey end to end in real Stata. Before the fix the
    do-file counted an int column as text, and Stata stopped with a type
    mismatch, r(109)."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_two(Path(cls._tmp.name), stata="real")
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_it_ran_and_saved_with_no_type_mismatch(self):
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        self.assertEqual(dup().RESOLVED,
                         found_of(self.result, "answers.dta")["status"])
        for run in ("check_run", "final_run"):
            with self.subTest(run=run):
                outcome = self.result["stata"][run]
                self.assertEqual("", outcome["refused"])
                self.assertTrue(outcome["ok"], outcome.get("error_lines"))
                self.assertEqual([], [code for code in
                                      outcome.get("r_codes") or []])
        self.assertTrue(Path(self.result["saved"]).is_file())

    def test_the_stata_counts_match_the_tools_counts(self):
        plan = assembly._plan_view(self.result)
        self.assertEqual(1, len(plan["duplicate_rules"]))
        for run in ("check_run", "final_run"):
            outcome = self.result["stata"][run]
            for entry in plan["duplicate_rules"]:
                with self.subTest(run=run, dataset=entry["dataset"]):
                    counts = dup().stata_counts(outcome, entry["n"])
                    self.assertEqual(entry["rows"], counts["rows"])
                    self.assertEqual(entry["rows_after"], counts["after"])
                    self.assertEqual(0, counts["left"])
                    self.assertEqual(
                        [step["rows_dropped"] for step in entry["steps"]],
                        [rule["dropped"] for rule in counts["rules"]])
            self.assertEqual([], dup().stata_differences(plan, outcome))

    def test_stata_kept_the_rows_the_counts_decide(self):
        frame, _ = key_tools._read_dta(Path(self.result["saved"]))
        self.assertEqual(12, len(frame))
        self.assertFalse(frame.duplicated(["hhid", "pid"]).any())
        kept = set(int(v) for v in frame["rowid"].dropna())
        self.assertTrue(set(df.CMP_KEPT) <= kept)
        self.assertEqual(set(), {200, 101, 102, 103} & kept)


@needs_stata
class TestADoubleDateStillCountsTheIntColumns(unittest.TestCase):
    """The same survey with a double interview date, and no value label
    named. The pandas type then reads the date as a number and finds no
    label to look up, so the rule is accepted before the fix too, and the
    count lines of the byte, int and long columns are the ones Stata has
    to run. Before the fix it ran a string test on an int column and
    stopped with a type mismatch, r(109), and nothing was saved."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_two(Path(cls._tmp.name), stata="real",
                            double_date=True, meanings=df.CMP_NO_LABEL)
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_stata_runs_every_count_line(self):
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        for run in ("check_run", "final_run"):
            outcome = self.result["stata"][run]
            with self.subTest(run=run):
                self.assertTrue(outcome["ok"], outcome.get("error_lines"))
                self.assertEqual([], outcome.get("r_codes") or [])
        text = (self.built["out"] / assembly.DO_NAME).read_text(
            encoding="utf-8")
        for column in ("age", "educ", "wage", "intdate"):
            with self.subTest(column=column):
                self.assertIn("quietly replace _dup_nm = _dup_nm + 1 if "
                              f"!missing({column})", text.splitlines())
        frame, _ = key_tools._read_dta(Path(self.result["saved"]))
        self.assertEqual(12, len(frame))
        # With no label named, the code 98 is a value, so group 1 keeps
        # its second row: the one with the later date.
        self.assertTrue(set(df.CMP_KEPT_NO_LABEL)
                        <= set(int(v) for v in frame["rowid"].dropna()))


# ---------------------------------------------------------------------------
# 11. the best key survives the duplicate step
# ---------------------------------------------------------------------------


class TestTheBestKeyStaysInTheReport(unittest.TestCase):
    """The owner's own case, run to the end: the agent submits no key, so
    the best key is the one the code measured, and the duplicate step
    resolves it. Before the fix the key record of such a dataset was
    measured a second time, after the rules, so the written report said 0
    duplicate cases and a confirmed key while duplicate-resolution.md in
    the same folder said the dataset had duplicates."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = run_four(Path(cls._tmp.name), stata={},
                             keeps=("1 3",) * 3,
                             key_options={"submit_when_not_unique": False})
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_step_ran_on_the_best_key_of_every_dataset(self):
        self.assertEqual(dup().STEP_DONE,
                         self.result["duplicates"]["status"])
        for name in ("persons.dta", "exact.dta", "twice.dta", "people.dta"):
            with self.subTest(dataset=name):
                self.assertEqual(dup().RESOLVED,
                                 found_of(self.result, name)["status"])

    def test_each_record_keeps_the_duplicates_it_had(self):
        wanted = {"persons.dta": (["hhid", "pid"], 30, 30),
                  "exact.dta": (["hhid", "pid"], 6, 6),
                  "twice.dta": (["hhid", "pid"], 5, 5),
                  "people.dta": (["hhid", "pid", "round"], 4, 3)}
        for name, (key, rows, groups) in wanted.items():
            with self.subTest(dataset=name):
                record = key_of(self.result, name)
                self.assertEqual(key, record["key"])
                self.assertEqual(key_agent.NOT_UNIQUE, record["status"])
                self.assertEqual(rows, record["duplicates"])
                self.assertEqual(groups, record["duplicate_groups"])
                self.assertTrue(record["chosen_by_code"])
                self.assertTrue(record["duplicate_resolution"]["rules"])

    def test_the_written_report_keeps_the_flagged_count(self):
        markdown = (self.built["out"] / assembly.UNIQUE_ID_MD_NAME) \
            .read_text(encoding="utf-8")
        self.assertIn("| exact.dta | 6 **FLAGGED** | `hhid pid` |", markdown)
        self.assertIn("| persons.dta | 30 **FLAGGED** | `hhid pid` |",
                      markdown)
        self.assertNotIn("unique primary key confirmed", markdown)
        report = json.loads((self.built["out"] / assembly.UNIQUE_ID_JSON_NAME)
                            .read_text(encoding="utf-8"))
        found = {entry["dataset"]: entry for entry in report["datasets"]}
        self.assertEqual(6, found["exact.dta"]["duplicate_rows_on_key"])
        self.assertEqual(["hhid", "pid"],
                         found["exact.dta"]["candidate_key"])

    def test_the_plan_and_the_duplicate_report_agree(self):
        plan = json.loads((self.built["out"] / assembly.JSON_NAME)
                          .read_text(encoding="utf-8"))
        keys = {entry["dataset"]: entry for entry in plan["keys"]}
        rules = {entry["dataset"]: entry
                 for entry in plan["duplicate_rules"]}
        for name in rules:
            with self.subTest(dataset=name):
                self.assertEqual(keys[name]["duplicates"],
                                 rules[name]["duplicates"])
                self.assertEqual(keys[name]["key"], rules[name]["key"])
        self.assertIn("drop_exact", (self.built["out"]
                                     / "duplicate-resolution.md")
                      .read_text(encoding="utf-8"))

    def test_the_prep_chat_can_change_those_rules(self):
        """Both directions: the chat changes the rules of a dataset whose
        key the agent never submitted, and it still refuses a rule set
        that leaves duplicates."""
        import prep_tools  # noqa: PLC0415

        tools = prep_tools.PrepTools(self.built["survey"],
                                     prep_dir=self.built["out"],
                                     stata_dir=self.built["stata"])
        with mock.patch("ui.ask", lambda prompt: "yes"), \
                contextlib.redirect_stdout(io.StringIO()):
            said = tools.dispatch("set_duplicate_rules", {
                "dataset": "twice.dta",
                "rules": [{"rule": "keep_most_complete",
                           "panel_columns": ["round"]}],
                "nature": "the same person twice",
                "reason": "the person keeps the most complete row"})
        self.assertNotIn("Nothing changed", said)
        self.assertTrue(said.startswith("set: the duplicate rules of "
                                        "twice.dta are keep_most_complete"),
                        said)
        with mock.patch("ui.ask", lambda prompt: "yes"), \
                contextlib.redirect_stdout(io.StringIO()):
            refused = tools.dispatch("set_duplicate_rules", {
                "dataset": "twice.dta", "rules": [{"rule": "drop_exact"}]})
        self.assertIn("refused: the resolved key hhid pid still repeats in "
                      "5 row(s)", refused)


if __name__ == "__main__":
    unittest.main()
