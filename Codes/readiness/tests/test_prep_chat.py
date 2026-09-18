"""Tests for the harmonization-prep agent: its tools, its gates, its stage.

No model and no network. The classification comes from a fake adapter,
the key agent from a scripted fake runner, and every gated verb is
answered by a fake keyboard. The tools themselves are the real ones, so
every test exercises the real allowed-column rule, the real measurements
and the real pandas run.
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_columns  # noqa: E402
import key_tools  # noqa: E402
import prep_tools  # noqa: E402
import readiness_chat as rc  # noqa: E402


class FakeOutcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    """Answers the classification from a script. No model, no network."""

    def __init__(self, answer):
        self.answer = answer

    def classify(self, packet):
        return FakeOutcome(json.loads(json.dumps(self.answer)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


def assemble(root: Path, builder=fixtures.build,
             master_folder: str = fixtures.MASTER_FOLDER,
             answer: dict | None = None, *, yes: bool = True):
    """Build a survey, classify it, find its keys, and assemble it.

    The same path the prep pipeline takes, with a fake adapter and a fake
    runner in place of the two model sessions. It leaves a real metadata
    folder behind: the classification table, the assembly plan, the
    do-file and the assembled dataset.
    """
    answer = answer if answer is not None else fixtures.CLASSIFICATION_ANSWER
    survey = builder(root)
    stata = survey / master_folder / "Data" / "Stata"
    out = root / f"out-{survey.name}"
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(answer))
    dc.write_reports(classification, out)
    reader = key_tools.DatasetReader(stata)
    session = key_agent.KeySession(reader, reader.names())
    result = assembly.run(survey.name, stata, out, classification,
                          fakes.GreedySearch(session), records=records,
                          confirm=lambda lines: yes, reader=reader,
                          session=session)
    return {"survey": survey, "stata": stata, "out": out, "result": result}


class Keyboard:
    """A fake person at the keyboard. Keeps every prompt it was shown."""

    def __init__(self, answer: str = "yes"):
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(str(prompt))
        return self.answer


# The run log is append-only and a typed no is an entry in it, so a
# snapshot that means "nothing changed" leaves the two logs out.
LOGS = ("data_log.jsonl", "data_log.md", "doc_log.jsonl", "doc_log.md")


def snapshot(folder: Path) -> dict[str, str]:
    """Every file under a folder except the run log, by its checksum."""
    out = {}
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file() and path.name not in LOGS:
            out[str(path.relative_to(folder))] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    return out


def plan_on_disk(out: Path) -> dict:
    return json.loads((Path(out) / assembly.JSON_NAME).read_text())


# ---------------------------------------------------------------------------
# the stage rule, both directions
# ---------------------------------------------------------------------------


class TestTheStageRule(unittest.TestCase):
    """Every new tool belongs to prep, and readiness says so."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def tools(self, stage: str):
        return rc.build_tools(self.built["out"], None,
                              survey_root=self.built["survey"], stage=stage)

    def test_the_two_name_lists_are_the_same(self):
        self.assertEqual(tuple(rc.ASSEMBLY_TOOLS), prep_tools.TOOL_NAMES)

    def test_the_names_are_all_in_the_refused_set(self):
        self.assertTrue(set(prep_tools.TOOL_NAMES) <= rc.PREP_STAGE_TOOLS)

    def test_the_prep_stage_mounts_every_new_tool(self):
        tools, _ = self.tools("prep")
        names = {t["name"] for t in tools}
        for name in prep_tools.TOOL_NAMES:
            self.assertIn(name, names)

    def test_no_tool_name_is_mounted_twice(self):
        """Two schemas of one name make the provider choose, and the chat
        would then run a tool nobody picked."""
        tools, _ = self.tools("prep")
        names = [t["name"] for t in tools]
        self.assertEqual(sorted(names), sorted(set(names)))

    def test_the_readiness_stage_mounts_none_of_them(self):
        tools, _ = self.tools("readiness")
        names = {t["name"] for t in tools}
        for name in prep_tools.TOOL_NAMES:
            self.assertNotIn(name, names)

    def test_the_readiness_stage_answers_each_one_with_the_pointer(self):
        _, dispatch = self.tools("readiness")
        for name in prep_tools.TOOL_NAMES:
            answer = dispatch(name, {})
            self.assertEqual(rc.PREP_STAGE_REPLY, answer, name)
            self.assertIn("harmonization-prep", answer)

    def test_the_prep_stage_reaches_each_one(self):
        """Every new name reaches its own method in prep_tools, through
        the chat's own dispatch. The keyboard says no, so the three write
        verbs reach their gate and stop there."""
        from unittest import mock

        _, dispatch = self.tools("prep")
        keyboard = Keyboard("no")
        # test_assembly_do looks for Stata before it asks. A stand-in path
        # lets it reach its gate on a machine with no Stata; the typed no
        # means nothing runs it.
        with mock.patch.object(prep_tools.ui, "ask", keyboard), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value="/no/stata/needed"):
            for name in prep_tools.TOOL_NAMES:
                args = {}
                if name == "measure_key":
                    args = {"dataset": "hh.dta", "columns": ["hhid"]}
                if name == "explain_duplicates":
                    args = {"dataset": "persons_jan.dta", "key": ["hhid"]}
                if name == "compare_columns":
                    args = {"file_a": "hh.dta", "file_b": "persons_jan.dta",
                            "column": "hhid"}
                if name == "set_assembly_step":
                    args = {"action": "drop", "dataset": "hh.dta"}
                with redirect_stdout(io.StringIO()):
                    answer = dispatch(name, args)
                self.assertNotEqual(rc.PREP_STAGE_REPLY, answer, name)
                self.assertNotIn("unknown tool", answer, name)
                self.assertNotIn("tool " + name + " failed", answer, name)
                if name in prep_tools.GATED_NAMES:
                    self.assertIn("did not confirm", answer, name)
        self.assertEqual(len(prep_tools.GATED_NAMES), len(keyboard.prompts))

    def test_the_prep_prompt_names_the_tables_and_the_rules(self):
        note = rc.prep_stage_note()
        for phrase in ("dataset classification", "assembly plan",
                       "sampling and household identification",
                       "fixed rule", "MEASURE BEFORE YOU PROPOSE",
                       "m:m", "typed yes"):
            self.assertIn(phrase.lower(), note.lower(), phrase)

    def test_the_prompt_is_added_only_outside_the_readiness_stage(self):
        self.assertNotIn(rc.prep_stage_note().strip()[:40], rc.SYSTEM)
        self.assertNotIn(rc.prep_stage_note().strip()[:40],
                         rc.READINESS_STAGE_NOTE)


# ---------------------------------------------------------------------------
# the read and measure tools
# ---------------------------------------------------------------------------


class TestTheFreeTools(unittest.TestCase):
    """Read and measure. Free, local, silent, and never a data value."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))
        tools, dispatch = rc.build_tools(
            cls.built["out"], None, survey_root=cls.built["survey"],
            stage="prep")
        cls.chat = SimpleNamespace(tools=tools, dispatch=dispatch)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_read_classification_names_the_master_and_its_rule(self):
        answer = self.chat.dispatch("read_classification", {})
        self.assertIn("persons_jan.dta", answer)
        blob = json.loads(answer.split("\n", 1)[1].rsplit("\n", 1)[0])
        self.assertEqual("persons_jan.dta", blob["master"])
        self.assertTrue(blob["master_rule"])
        self.assertIn("cannot change it", blob["the_master_rule_is_fixed"])

    def test_read_assembly_plan_carries_the_steps_and_the_freshness(self):
        answer = self.chat.dispatch("read_assembly_plan", {})
        blob = json.loads(answer.split("\n", 1)[1].rsplit("\n", 1)[0])
        self.assertEqual("persons_jan.dta", blob["master"])
        inputs = [step["input"] for step in blob["steps"]]
        self.assertIn("persons_feb.dta", inputs)
        self.assertIn("educ.dta", inputs)
        self.assertIn("hh.dta", inputs)
        self.assertTrue(blob["assembly_do_on_disk"])
        self.assertIn("plan_fingerprint", blob)

    def test_describe_datasets_gives_the_columns_and_the_level(self):
        answer = self.chat.dispatch("describe_datasets", {"dataset": "hh.dta"})
        blob = json.loads(answer)
        self.assertEqual(1, len(blob))
        entry = blob[0]
        self.assertEqual("hh.dta", entry["dataset"])
        self.assertEqual("household", entry["level"])
        self.assertEqual(["hhid"], entry["key"])
        names = {column["column"] for column in entry["columns_shown"]}
        self.assertEqual(names, {"hhid", "psu", "strata", "region",
                                 "hh_size", "income", "hh_note"})
        by_name = {c["column"]: c for c in entry["columns_shown"]}
        self.assertTrue(by_name["hhid"]["a_key_may_use_it"])
        self.assertFalse(by_name["income"]["a_key_may_use_it"])

    def test_describe_datasets_covers_every_dataset_by_default(self):
        blob = json.loads(self.chat.dispatch("describe_datasets", {}))
        self.assertEqual({"hh.dta", "persons_jan.dta", "persons_feb.dta",
                          "educ.dta"},
                         {entry["dataset"] for entry in blob})

    def test_measure_key_counts_and_never_returns_a_value(self):
        answer = json.loads(self.chat.dispatch(
            "measure_key", {"dataset": "hh.dta", "columns": ["hhid"]}))
        self.assertEqual(fixtures.HOUSEHOLDS_IN_HH_FILE, answer["rows"])
        self.assertTrue(answer["unique"])
        self.assertEqual(0, answer["duplicates"])

    def test_compare_columns_says_what_each_side_holds(self):
        answer = json.loads(self.chat.dispatch(
            "compare_columns", {"file_a": "hh.dta",
                                "file_b": "persons_jan.dta",
                                "column": "hhid"}))
        self.assertEqual(fixtures.HOUSEHOLDS_IN_HH_FILE, answer["distinct_a"])
        self.assertEqual(fixtures.HOUSEHOLDS, answer["distinct_b"])
        self.assertFalse(answer["one_side_is_text_and_the_other_a_number"])


class TestTheAllowedColumnRuleInsideTheChat(unittest.TestCase):
    """A characteristic of the person can never enter a key, and the chat
    enforces exactly the rule key_columns.py states."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))
        _, dispatch = rc.build_tools(
            cls.built["out"], None, survey_root=cls.built["survey"],
            stage="prep")
        cls.chat = SimpleNamespace(dispatch=dispatch)
        cls.reader = key_tools.DatasetReader(cls.built["stata"])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_measure_key_refuses_a_characteristic_of_the_person(self):
        for dataset, column in (("persons_jan.dta", "age"),
                                ("persons_jan.dta", "sex"),
                                ("persons_jan.dta", "wage"),
                                ("hh.dta", "income"),
                                ("educ.dta", "educy")):
            answer = self.chat.dispatch("measure_key",
                                   {"dataset": dataset, "columns": [column]})
            self.assertIn(f"{column} is refused as a key column", answer)
            self.assertIn("A key column must be a sampling or an "
                          "identification variable", answer)
            self.assertNotIn('"rows"', answer)

    def test_compare_columns_refuses_the_same_columns(self):
        """CHANGED. The column was age. The owner's veto (a) keeps a
        characteristic of the person out of the PRIMARY key of a survey
        file, and compare_columns reads a join column, so age is no longer
        refused here. wage is refused for every purpose, by veto (c)."""
        answer = self.chat.dispatch("compare_columns",
                               {"file_a": "persons_jan.dta",
                                "file_b": "persons_feb.dta",
                                "column": "wage"})
        self.assertIn("wage is refused as a key column", answer)

    def test_set_assembly_step_refuses_the_same_columns(self):
        with redirect_stdout(io.StringIO()):
            answer = self.chat.dispatch("set_assembly_step",
                                   {"action": "set_key", "dataset": "hh.dta",
                                    "key": ["hhid", "income"]})
        self.assertIn("income is refused as a key column", answer)

    def test_the_chat_accepts_exactly_what_key_columns_allows(self):
        """Column by column, over every dataset of the survey. The chat
        and key_columns.decide must never disagree."""
        checked = 0
        for dataset in self.reader.names():
            for column, label in self.reader.columns(dataset):
                allowed = key_columns.decide(column, label).allowed
                answer = self.chat.dispatch("measure_key",
                                       {"dataset": dataset,
                                        "columns": [column]})
                refused = "is refused as a key column" in answer
                self.assertEqual(allowed, not refused,
                                 f"{dataset}.{column}")
                checked += 1
        self.assertGreater(checked, 20)


class TestExplainDuplicatesInThePrepChat(unittest.TestCase):
    """The prep agent can look into the duplicates a key leaves. Free,
    silent and never a value, like measure_key. Readiness refuses it."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))
        cls.out = cls.built["out"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def tools(self, stage: str):
        return rc.build_tools(self.out, None,
                              survey_root=self.built["survey"], stage=stage)

    CALL = {"dataset": "persons_jan.dta", "key": ["hhid"]}

    def test_the_readiness_stage_refuses_it(self):
        tools, dispatch = self.tools("readiness")
        self.assertNotIn("explain_duplicates", {t["name"] for t in tools})
        self.assertIn("explain_duplicates", rc.PREP_STAGE_TOOLS)
        self.assertEqual(rc.PREP_STAGE_REPLY,
                         dispatch("explain_duplicates", self.CALL))

    def test_the_prep_stage_runs_it(self):
        tools, dispatch = self.tools("prep")
        self.assertIn("explain_duplicates", {t["name"] for t in tools})
        answer = json.loads(dispatch("explain_duplicates", self.CALL))
        # 60 households of 2 or 3 persons: 150 rows, 90 duplicates on hhid.
        self.assertEqual(150, answer["rows"])
        self.assertEqual(90, answer["duplicates"])
        self.assertEqual(0, answer["exact_copies"])
        self.assertEqual(90, answer["other_collisions"])
        ranked = answer["columns_that_would_split_them"]
        self.assertEqual("pid", ranked[0]["column"])
        self.assertEqual(0, ranked[0]["duplicates_left_if_added"])
        month = next(e for e in ranked if e["column"] == "month")
        self.assertEqual(90, month["duplicates_left_if_added"])

    def test_it_refuses_a_characteristic_of_the_person(self):
        _, dispatch = self.tools("prep")
        answer = dispatch("explain_duplicates",
                          {"dataset": "persons_jan.dta",
                           "key": ["hhid", "age"]})
        self.assertIn("age is refused as a key column of persons_jan.dta",
                      answer)
        self.assertIn("A key column must be a sampling or an "
                      "identification variable", answer)
        self.assertNotIn('"duplicates"', answer)

    def test_it_asks_nothing_and_writes_nothing(self):
        self.assertNotIn("explain_duplicates", rc.GATED_TOOLS)
        self.assertNotIn("explain_duplicates", prep_tools.GATED_NAMES)
        _, dispatch = self.tools("prep")
        before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in sorted(self.out.rglob("*")) if path.is_file()}
        keyboard = Keyboard("yes")
        from unittest import mock

        with mock.patch.object(prep_tools.ui, "ask", keyboard):
            answer = json.loads(dispatch("explain_duplicates", self.CALL))
        self.assertEqual(90, answer["duplicates"])
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(self.out.rglob("*")) if path.is_file()}
        self.assertEqual(before, after)
        self.assertEqual([], keyboard.prompts)

    def test_no_sentinel_reaches_the_answer(self):
        _, dispatch = self.tools("prep")
        reader = key_tools.DatasetReader(self.built["stata"])
        parts = []
        for dataset in reader.names():
            for column in key_columns.split_columns(
                    reader.columns(dataset))[0]:
                parts.append(dispatch("explain_duplicates",
                                      {"dataset": dataset,
                                       "key": [column.column]}))
        text = "\n".join(parts)
        self.assertIn('"duplicates"', text)
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)

    def test_the_prep_prompt_tells_the_agent_when_to_use_it(self):
        note = rc.prep_stage_note()
        self.assertIn("call explain_duplicates", note)
        self.assertIn("why a key leaves duplicates", note)


# ---------------------------------------------------------------------------
# the gates
# ---------------------------------------------------------------------------


class TestNothingWritesWithoutAYes(unittest.TestCase):
    """Each write verb asks, and a typed no changes nothing on disk."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.built = assemble(Path(self._tmp.name))
        self.out = self.built["out"]
        self.prep = prep_tools.PrepTools(self.built["survey"],
                                         metadata_dir=self.out)

    def test_a_declined_change_changes_nothing_on_disk(self):
        before = snapshot(self.out)
        keyboard = Keyboard("no")
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step(
                "drop", "hh.dta", confirm=keyboard)
        self.assertIn("did not confirm", answer)
        self.assertEqual(before, snapshot(self.out))
        self.assertTrue(keyboard.prompts)

    def test_a_declined_run_writes_no_dataset(self):
        (self.out / assembly.DATA_NAME).unlink(missing_ok=True)
        before = snapshot(self.out)
        with redirect_stdout(io.StringIO()):
            answer = self.prep.run_assembly(confirm=Keyboard("no"))
        self.assertIn("did not confirm", answer)
        self.assertEqual(before, snapshot(self.out))
        self.assertFalse((self.out / assembly.DATA_NAME).exists())

    def test_a_declined_do_file_leaves_the_old_one(self):
        (self.out / assembly.DO_NAME).write_text("* an older do-file\n")
        before = snapshot(self.out)
        with redirect_stdout(io.StringIO()):
            answer = self.prep.write_assembly_do(confirm=Keyboard("no"))
        self.assertIn("did not confirm", answer)
        self.assertEqual(before, snapshot(self.out))
        self.assertEqual("* an older do-file\n",
                         (self.out / assembly.DO_NAME).read_text())

    def test_the_read_tools_write_nothing_at_all(self):
        """The six free tools are asked nothing and change nothing, not
        even the run log."""
        _, dispatch = rc.build_tools(self.out, None,
                                     survey_root=self.built["survey"],
                                     stage="prep")
        every = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(self.out.rglob("*")) if path.is_file()}
        for name in prep_tools.TOOL_NAMES:
            if name in prep_tools.GATED_NAMES:
                continue
            args = {}
            if name == "measure_key":
                args = {"dataset": "hh.dta", "columns": ["hhid"]}
            if name == "explain_duplicates":
                args = {"dataset": "persons_jan.dta", "key": ["hhid"]}
            if name == "compare_columns":
                args = {"file_a": "hh.dta", "file_b": "persons_jan.dta",
                        "column": "hhid"}
            dispatch(name, args)
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(self.out.rglob("*")) if path.is_file()}
        self.assertEqual(every, after)

    def test_every_write_verb_is_in_the_gated_set(self):
        for name in prep_tools.GATED_NAMES:
            self.assertIn(name, rc.GATED_TOOLS, name)
        with self.assertRaises(ValueError):
            rc.assert_no_gated_tools(prep_tools.tool_schemas())

    def test_a_declined_change_is_recorded_in_the_run_log(self):
        with redirect_stdout(io.StringIO()):
            self.prep.set_assembly_step("drop", "hh.dta",
                                        confirm=Keyboard("no"))
        text = (self.out / "data_log.jsonl").read_text()
        self.assertIn('"outcome": "declined"', text)


class TestAChangeIsMeasuredFirst(unittest.TestCase):
    """set_assembly_step runs the changed plan before it asks, and it
    refuses a change that makes a join m:m."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def build(self, builder=fixtures.build,
              master_folder=fixtures.MASTER_FOLDER, answer=None):
        self.built = assemble(Path(self._tmp.name), builder, master_folder,
                              answer)
        self.out = self.built["out"]
        self.prep = prep_tools.PrepTools(self.built["survey"],
                                         metadata_dir=self.out)
        return self.built

    def test_a_key_that_makes_the_join_m_to_m_is_refused(self):
        self.build()
        before = snapshot(self.out)
        keyboard = Keyboard("yes")
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step(
                "set_key", "educ.dta", key=["hhid", "pid"],
                confirm=keyboard)
        self.assertIn("m:m", answer)
        self.assertIn("invent rows", answer)
        # Refused before anybody was asked, and nothing on disk moved.
        self.assertEqual([], keyboard.prompts)
        self.assertEqual(before, snapshot(self.out))

    def test_restoring_a_dataset_the_plan_refused_stays_refused(self):
        self.build(fixtures.build_two_rosters, "TWO_2026_LFS_V01_M",
                   fixtures.TWO_ROSTERS_ANSWER)
        plan = plan_on_disk(self.out)
        left_out = [gone["dataset"] for gone in plan["left_out"]]
        self.assertTrue(left_out, "the fixture must leave one roster out")
        keyboard = Keyboard("yes")
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step(
                "restore", left_out[0], key=["hhid"], confirm=keyboard)
        self.assertIn("m:m", answer)
        self.assertEqual([], keyboard.prompts)

    def test_a_change_that_stops_a_step_is_refused(self):
        self.build(fixtures.build_household_person_job,
                   "HPJ_2026_LFS_V01_M",
                   fixtures.HOUSEHOLD_PERSON_JOB_ANSWER)
        before = snapshot(self.out)
        keyboard = Keyboard("yes")
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step(
                "drop", "persons.dta", confirm=keyboard)
        self.assertIn("refused", answer)
        self.assertEqual([], keyboard.prompts)
        self.assertEqual(before, snapshot(self.out))

    def test_a_changed_step_is_re_measured(self):
        """A stored expectation that is wrong is corrected from the data,
        and the correction is said out loud."""
        self.build()
        path = self.out / assembly.JSON_NAME
        blob = json.loads(path.read_text())
        for step in blob["steps"]:
            if step["input"] == "educ.dta":
                self.assertEqual(assembly.ONE_TO_ONE, step["expected"])
                step["expected"] = assembly.MANY_TO_ONE
        path.write_text(json.dumps(blob, indent=2))
        keyboard = Keyboard("yes")
        screen = io.StringIO()
        with redirect_stdout(screen):
            answer = self.prep.set_assembly_step(
                "set_key", "educ.dta", key=["pid", "hhid", "month"],
                confirm=keyboard)
        self.assertIn("changed:", answer)
        after = plan_on_disk(self.out)
        educ = next(s for s in after["steps"] if s["input"] == "educ.dta")
        self.assertEqual(["pid", "hhid", "month"], educ["key"])
        self.assertEqual(assembly.ONE_TO_ONE, educ["expected"])
        shown = screen.getvalue() + " ".join(keyboard.prompts)
        self.assertIn("re-measured", shown)

    def test_the_four_actions_all_work_and_stay_measured(self):
        """set_order moves a step, drop takes one out, restore puts it
        back, and set_key changes a key. Each one is measured first."""
        self.build()
        keyboard = Keyboard("yes")
        with redirect_stdout(io.StringIO()):
            moved = self.prep.set_assembly_step("set_order", "hh.dta",
                                                position=2,
                                                confirm=keyboard)
        self.assertIn("changed:", moved)
        after = plan_on_disk(self.out)
        self.assertEqual("hh.dta", after["steps"][1]["input"])
        with redirect_stdout(io.StringIO()):
            gone = self.prep.set_assembly_step("drop", "hh.dta",
                                               confirm=keyboard)
        self.assertIn("changed:", gone)
        self.assertNotIn("hh.dta",
                         [s["input"] for s in plan_on_disk(self.out)["steps"]])
        with redirect_stdout(io.StringIO()):
            back = self.prep.set_assembly_step("restore", "hh.dta",
                                               key=["hhid"],
                                               confirm=keyboard)
        self.assertIn("changed:", back)
        blob = plan_on_disk(self.out)
        step = next(s for s in blob["steps"] if s["input"] == "hh.dta")
        self.assertEqual(["hhid"], step["key"])
        # The default the restore wrote was m:1, and the measurement
        # confirms it here rather than trusting it.
        self.assertEqual(assembly.MANY_TO_ONE, step["expected"])
        self.assertNotIn("hh.dta",
                         [g["dataset"] for g in blob["left_out"]])

    def test_the_chat_reads_m_to_m_the_way_the_step_does(self):
        """cardinality_of and _decide_merge must give the same word for
        the same pair of measurements."""
        for master_unique in (True, False):
            for using_unique in (True, False):
                measured = {"master_unique_on_the_key": master_unique,
                            "using_unique_on_the_key": using_unique}
                mine = prep_tools.cardinality_of(measured)
                decided, reason = assembly._decide_merge(
                    {"key": ["hhid"], "unique": using_unique},
                    ["hhid"], master_unique, True)
                if decided is None:
                    self.assertEqual("m:m", mine)
                    self.assertIn("m:m", reason)
                else:
                    self.assertEqual(decided[1], mine)

    def test_the_panel_shows_the_measured_plan_before_the_question(self):
        self.build()
        keyboard = Keyboard("no")
        screen = io.StringIO()
        with redirect_stdout(screen):
            self.prep.set_assembly_step("drop", "hh.dta", confirm=keyboard)
        shown = screen.getvalue()
        self.assertIn("measured on this laptop", shown)
        self.assertIn("persons_feb.dta", shown)
        self.assertIn("educ.dta", shown)


class TestTheChangeRunAndDoFileAgree(unittest.TestCase):
    """After a change the agent made, the plan, the assembled dataset and
    assembly.do are the same plan."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))
        cls.out = cls.built["out"]
        cls.prep = prep_tools.PrepTools(cls.built["survey"],
                                        metadata_dir=cls.out)
        with redirect_stdout(io.StringIO()):
            cls.changed = cls.prep.set_assembly_step(
                "drop", "hh.dta", confirm=Keyboard("yes"))
            cls.ran = cls.prep.run_assembly(confirm=Keyboard("yes"))
            cls.wrote = cls.prep.write_assembly_do(confirm=Keyboard("yes"))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def plan(self):
        return plan_on_disk(self.out)

    def test_the_change_went_in(self):
        self.assertIn("changed:", self.changed)
        blob = self.plan()
        self.assertNotIn("hh.dta", [s["input"] for s in blob["steps"]])
        self.assertIn("hh.dta",
                      [g["dataset"] for g in blob["left_out"]])

    def test_the_three_fingerprints_are_one_fingerprint(self):
        stamp = self.plan()["prep_chat"]
        self.assertEqual(stamp["plan_fingerprint"],
                         stamp["do_file_fingerprint"])
        self.assertEqual(stamp["plan_fingerprint"],
                         stamp["assembled_fingerprint"])
        self.assertEqual(stamp["plan_fingerprint"],
                         prep_tools.fingerprint(prep_tools.plan_of(
                             self.plan())))

    def test_the_do_file_is_the_do_file_of_the_plan_on_disk(self):
        blob = self.plan()
        expected = assembly.do_file_text(
            prep_tools.plan_of(blob), self.prep.stata_dir, self.out,
            str(blob["survey"]))
        written = (self.out / assembly.DO_NAME).read_text()
        # The header carries the time it was written, so compare the body.
        self.assertEqual(expected.split("\n", 6)[6], written.split("\n", 6)[6])

    def test_the_do_file_names_every_step_in_order(self):
        written = (self.out / assembly.DO_NAME).read_text()
        commands = [line for line in written.splitlines()
                    if line.startswith(("use ", "append ", "merge "))]
        self.assertFalse([line for line in commands if "hh.dta" in line],
                         "the dropped dataset must not be a command")
        places = [written.index(step["input"])
                  for step in self.plan()["steps"]]
        self.assertEqual(places, sorted(places))

    def test_the_assembled_dataset_holds_what_the_run_measured(self):
        import pandas as pd

        blob = self.plan()
        frame = pd.read_stata(self.out / assembly.DATA_NAME)
        self.assertEqual(blob["run"]["rows"], len(frame))
        self.assertEqual(blob["run"]["columns"], len(frame.columns))
        # hh.dta was dropped, so its own columns are not in the dataset
        # and not in the do-file either.
        self.assertNotIn("hh_size", frame.columns)


class TestAChangeMakesTheOtherFilesStale(unittest.TestCase):
    """A plan that changed after the do-file was written says so."""

    def test_a_later_change_marks_the_two_files_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp))
            prep = prep_tools.PrepTools(built["survey"],
                                        metadata_dir=built["out"])
            with redirect_stdout(io.StringIO()):
                prep.write_assembly_do(confirm=Keyboard("yes"))
            fresh = json.loads(prep.read_assembly_plan()
                               .split("\n", 1)[1].rsplit("\n", 1)[0])
            self.assertTrue(fresh["assembly_do_matches_the_plan"])
            self.assertTrue(fresh["assembled_dataset_matches_the_plan"])
            with redirect_stdout(io.StringIO()):
                prep.set_assembly_step("drop", "hh.dta",
                                       confirm=Keyboard("yes"))
            stale = json.loads(prep.read_assembly_plan()
                               .split("\n", 1)[1].rsplit("\n", 1)[0])
            self.assertFalse(stale["assembly_do_matches_the_plan"])
            self.assertFalse(stale["assembled_dataset_matches_the_plan"])


# ---------------------------------------------------------------------------
# the boundary
# ---------------------------------------------------------------------------


class TestNoValueLeaves(unittest.TestCase):
    """The fixture hides two sentinels in its data cells. Neither may
    reach the model, the transcript, or any file this chat writes."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))
        cls.out = cls.built["out"]
        _, dispatch = rc.build_tools(
            cls.out, None, survey_root=cls.built["survey"], stage="prep")
        cls.chat = SimpleNamespace(dispatch=dispatch)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def everything_the_model_and_the_person_see(self) -> str:
        parts = [rc.prep_stage_note()]
        parts += [json.dumps(schema) for schema in prep_tools.tool_schemas()]
        parts.append(self.chat.dispatch("read_classification", {}))
        parts.append(self.chat.dispatch("read_assembly_plan", {}))
        parts.append(self.chat.dispatch("describe_datasets", {}))
        reader = key_tools.DatasetReader(self.built["stata"])
        for dataset in reader.names():
            parts.append(self.chat.dispatch("describe_datasets",
                                       {"dataset": dataset}))
            for column, label in reader.columns(dataset):
                parts.append(self.chat.dispatch(
                    "measure_key", {"dataset": dataset, "columns": [column]}))
        for other in ("persons_feb.dta", "educ.dta"):
            for column, _ in reader.columns("persons_jan.dta"):
                parts.append(self.chat.dispatch(
                    "compare_columns", {"file_a": "persons_jan.dta",
                                        "file_b": other, "column": column}))
        prep = prep_tools.PrepTools(self.built["survey"],
                                    metadata_dir=self.out)
        keyboard = Keyboard("yes")
        screen = io.StringIO()
        with redirect_stdout(screen):
            parts.append(prep.set_assembly_step("drop", "hh.dta",
                                                confirm=keyboard))
            parts.append(prep.run_assembly(confirm=keyboard))
            parts.append(prep.write_assembly_do(confirm=keyboard))
        parts.append(screen.getvalue())
        parts += keyboard.prompts
        for name in (assembly.JSON_NAME, assembly.MD_NAME, assembly.DO_NAME):
            parts.append((self.out / name).read_text())
        return "\n".join(parts)

    def test_neither_sentinel_appears_anywhere(self):
        everything = self.everything_the_model_and_the_person_see()
        self.assertNotIn(fixtures.SENTINEL_TEXT, everything)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), everything)

    def test_the_sentinels_really_are_in_the_data(self):
        """The guard above is worth nothing if the fixture lost them."""
        import pandas as pd

        frame = pd.read_stata(self.built["stata"] / "persons_jan.dta")
        self.assertIn(fixtures.SENTINEL_TEXT, set(frame["contact"]))
        self.assertEqual(float(fixtures.SENTINEL_NUMBER),
                         float(frame["wage"].max()))


# ---------------------------------------------------------------------------
# the second visit
# ---------------------------------------------------------------------------


class TestStartingTheAgentAgainLater(unittest.TestCase):
    """--chat-only opens the agent on a survey that already has reports."""

    def test_the_flag_runs_no_step_and_opens_the_chat(self):
        import run_harmonization_prep as prep_run
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp))
            calls = []

            class Done:
                returncode = 0

            def fake_run(command, *args, **kwargs):
                calls.append(list(command))
                return Done()

            with mock.patch.object(prep_run.subprocess, "run", fake_run), \
                    mock.patch.object(prep_run, "build_the_profiles",
                                      side_effect=AssertionError(
                                          "no step may run")), \
                    mock.patch.object(prep_run, "ensure_dependencies",
                                      lambda **kw: None), \
                    mock.patch.object(prep_run, "find_work_folder",
                                      lambda survey: built["out"].parent):
                (built["out"].parent / "metadata").mkdir(exist_ok=True)
                with redirect_stdout(io.StringIO()):
                    code = prep_run.main([str(built["survey"]),
                                          "--chat-only", "--no-short-paths"])
            self.assertEqual(0, code)
            self.assertEqual(1, len(calls))
            self.assertIn("readiness_chat.py", " ".join(calls[0]))
            self.assertIn("--stage", calls[0])
            self.assertEqual("prep", calls[0][calls[0].index("--stage") + 1])

    def test_the_offer_says_what_the_agent_can_do(self):
        import run_harmonization_prep as prep_run

        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp))
            lines = prep_run.prep_agent_lines(built["out"])
        text = "\n".join(lines)
        self.assertIn("assembly-plan.json", text)
        self.assertIn("dataset-classification.json", text)
        self.assertIn("typed yes", text)
        self.assertIn("BILLABLE", text)
        self.assertIn("fixed rule", text)
        # The box is the person's consent context, so the sentence about
        # data values has to be true of the whole agent. It is scoped to
        # the readings and the measurements, and the two tools that do
        # send values are named.
        self.assertNotIn("It never sees a data value.", text)
        self.assertIn("never a data value", text)
        self.assertIn("preview_rows", text)


# ---------------------------------------------------------------------------
# what a panel promises is what the tool does
# ---------------------------------------------------------------------------


class TestThePanelPromisesOnlyWhatItDoes(unittest.TestCase):
    """A gate that states a false consequence is the failure this design
    exists to prevent. Each panel is held to what its own tool writes."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.built = assemble(Path(self._tmp.name))
        self.out = self.built["out"]
        self.prep = prep_tools.PrepTools(self.built["survey"],
                                         metadata_dir=self.out)

    def panel_of(self, call) -> str:
        screen = io.StringIO()
        keyboard = Keyboard("no")
        with redirect_stdout(screen):
            call(keyboard)
        return screen.getvalue() + " ".join(keyboard.prompts)

    def test_the_run_panel_does_not_promise_the_do_file(self):
        shown = self.panel_of(lambda kb: self.prep.run_assembly(confirm=kb))
        self.assertIn("RUN the assembly plan", shown)
        self.assertNotIn("written either way", shown)
        self.assertIn("is not rewritten by this question", shown)
        self.assertIn("write_assembly_do", shown)

    def test_the_assembly_step_keeps_its_own_sentence(self):
        """The other direction: the step writes the do-file either way,
        so its own panel still says so."""
        plan = prep_tools.plan_of(plan_on_disk(self.out))
        text = "\n".join(assembly.confirm_lines(plan, self.out))
        self.assertIn("written either way", text)

    def test_a_run_really_leaves_the_do_file_alone(self):
        """The panel is true because the tool behaves that way: a change
        and an approved run leave assembly.do on the older plan."""
        before = (self.out / assembly.DO_NAME).read_text()
        with redirect_stdout(io.StringIO()):
            self.prep.set_assembly_step("set_key", "educ.dta",
                                        key=["pid", "hhid", "month"],
                                        confirm=Keyboard("yes"))
            self.prep.run_assembly(confirm=Keyboard("yes"))
        self.assertEqual(before, (self.out / assembly.DO_NAME).read_text())
        read = json.loads(self.prep.read_assembly_plan()
                          .split("\n", 1)[1].rsplit("\n", 1)[0])
        self.assertFalse(read["assembly_do_matches_the_plan"])

    def test_the_panel_does_not_claim_zero_rows_when_no_step_is_left(self):
        """The drop that empties the plan leaves the master alone, and
        the master is not an empty dataset."""
        with redirect_stdout(io.StringIO()):
            for name in ("educ.dta", "hh.dta"):
                self.prep.set_assembly_step("drop", name,
                                            confirm=Keyboard("yes"))
        last = self.panel_of(
            lambda kb: self.prep.set_assembly_step("drop", "persons_feb.dta",
                                                   confirm=kb))
        self.assertNotIn("gives 0 row(s)", last)
        self.assertIn("no step is left", last)
        frame = self.prep.reader().frame("persons_jan.dta")
        self.assertIn(f"{len(frame)} row(s)", last)
        self.assertIn(f"{len(frame.columns)} column(s)", last)
        # The agent reads the answer, not the panel, so the answer may
        # not carry the same false number.
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step("drop", "persons_feb.dta",
                                                 confirm=Keyboard("yes"))
        self.assertNotIn("gives 0 row(s)", answer)
        self.assertIn("No step is left", answer)
        self.assertIn(f"{len(frame)} row(s)", answer)
        # The run log keeps the same number, because it is the record of
        # what the person approved.
        entries = [json.loads(line) for line
                   in (self.out / "data_log.jsonl").read_text().splitlines()]
        last = [e for e in entries
                if e.get("kind") == "assembly_plan_changed"][-1]
        self.assertEqual(0, last["steps"])
        self.assertEqual(len(frame), last["measured_rows"])


class TestSetKeyOnAnAppendStep(unittest.TestCase):
    """Every append shares one key, so the step and the plan must say the
    same thing and the duplicate count must be measured on that key."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.built = assemble(Path(self._tmp.name))
        self.out = self.built["out"]
        self.prep = prep_tools.PrepTools(self.built["survey"],
                                         metadata_dir=self.out)

    def test_the_step_key_the_append_key_and_the_count_are_one_key(self):
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step("set_key", "persons_feb.dta",
                                                 key=["hhid", "pid"],
                                                 confirm=Keyboard("yes"))
            self.assertIn("changed:", answer)
            self.prep.run_assembly(confirm=Keyboard("yes"))
        blob = plan_on_disk(self.out)
        step = next(s for s in blob["steps"]
                    if s["input"] == "persons_feb.dta")
        self.assertEqual(["hhid", "pid"], step["key"])
        self.assertEqual(["hhid", "pid"], blob["append_key"])
        measured = next(s for s in blob["run"]["steps"]
                        if s["input"] == "persons_feb.dta")
        # The truth, counted here from the two raw files.
        reader = self.prep.reader()
        import pandas as pd

        both = pd.concat([reader.frame("persons_jan.dta"),
                          reader.frame("persons_feb.dta")],
                         ignore_index=True, sort=False)
        truth = key_tools.measure_frame(both, step["key"])
        self.assertEqual(int(truth["duplicates"]),
                         int(measured["duplicates_on_the_key"]))
        self.assertTrue(int(truth["duplicates"]) > 0,
                        "the fixture must make this key repeat, or the "
                        "test proves nothing")

    def test_the_deeper_key_still_measures_zero(self):
        """The other direction: the key the plan already had repeats no
        row, and the count stays 0 after it is set again by hand."""
        with redirect_stdout(io.StringIO()):
            self.prep.set_assembly_step("set_key", "persons_feb.dta",
                                        key=["hhid", "pid", "month"],
                                        confirm=Keyboard("yes"))
            self.prep.run_assembly(confirm=Keyboard("yes"))
        blob = plan_on_disk(self.out)
        step = next(s for s in blob["steps"]
                    if s["input"] == "persons_feb.dta")
        self.assertEqual(["hhid", "pid", "month"], step["key"])
        self.assertEqual(["hhid", "pid", "month"], blob["append_key"])
        measured = next(s for s in blob["run"]["steps"]
                        if s["input"] == "persons_feb.dta")
        self.assertEqual(0, int(measured["duplicates_on_the_key"]))


class TestABadCallAnswersWithASentence(unittest.TestCase):
    """Every bad call to the change verb comes back as a sentence, never
    as a failed tool."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.built = assemble(Path(self._tmp.name))
        self.out = self.built["out"]
        self.prep = prep_tools.PrepTools(self.built["survey"],
                                         metadata_dir=self.out)

    def test_a_key_with_no_dataset_gives_a_sentence(self):
        before = snapshot(self.out)
        keyboard = Keyboard("no")
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step("set_key", "",
                                                 key=["hhid"],
                                                 confirm=keyboard)
        self.assertIn("dataset", answer)
        self.assertNotIn("Error", answer)
        self.assertNotIn("Traceback", answer)
        self.assertEqual([], keyboard.prompts)
        self.assertEqual(before, snapshot(self.out))

    def test_the_same_call_with_a_dataset_still_works(self):
        """The other direction: the guard stops nothing correct."""
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step("set_key", "educ.dta",
                                                 key=["pid", "hhid", "month"],
                                                 confirm=Keyboard("yes"))
        self.assertIn("changed:", answer)


if __name__ == "__main__":
    unittest.main()
