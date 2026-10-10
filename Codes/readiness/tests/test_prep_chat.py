"""Tests for the harmonization-prep agent: its tools, its gates, its stage.

No model and no network. The classification comes from a fake adapter,
the key agent from a scripted fake runner, and every gated verb is
answered by a fake keyboard. The tools themselves are the real ones, so
every test exercises the real allowed-column rule and the real
measurements. There is no pandas run: Stata runs assembly.do, and here
Stata is the fake of ``stata_fakes`` behind the real guard, or real
Stata where a test proves the data.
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
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402

REAL_STATA = stata_exec.find_stata_exe()

# The counts real Stata writes for the four-dataset fixture once hh.dta
# is dropped: the append and the 1:1 education merge.
NO_HH_COUNTS = {
    "master_rows": 150,
    "counts": {"1": {"APPEND": 150, "ROWS": 300},
               "2": {"MERGE1": 0, "MERGE2": 0, "MERGE3": 300, "ROWS": 300,
                     "KEPT": 300}},
    "final": [300, 13],
}


def stata_for(folder: Path, script: dict | None = None) -> str:
    """Real Stata when it is installed, else the fake behind the guard."""
    return REAL_STATA or str(stata_fakes.fake_exe(Path(folder),
                                                  script or NO_HH_COUNTS))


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
# snapshot that means "nothing changed" leaves the logs out.
# CHANGED (2026-09-19, one folder for prep). The prep agent writes its
# records into the prep log, prep_log.jsonl, in the prep folder. The
# snapshot leaves it out for the same reason it left out the data log.
LOGS = ("data_log.jsonl", "data_log.md", "doc_log.jsonl", "doc_log.md",
        "prep_log.jsonl", "prep_log.md")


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
        # CHANGED (2026-09-19, one folder for prep). The chat reads the
        # prep reports from the prep folder, prep_dir, and never from the
        # readiness folder. The fixture's out folder is both here.
        return rc.build_tools(self.built["out"], None,
                              survey_root=self.built["survey"], stage=stage,
                              prep_dir=self.built["out"])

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
        verbs reach their gate and stop there.

        CHANGED (2026-09-19, the duplicate step). set_duplicate_rules is
        a new gated verb. No dataset of this fixture keeps a duplicate on
        its key, so the tool has nothing to change and refuses before it
        asks: the test expects "Nothing changed" from it, and one prompt
        fewer than the gated names. tests/test_duplicate_step.py reaches
        its gate on a dataset with duplicates, with a no and with a
        yes."""
        from unittest import mock

        _, dispatch = self.tools("prep")
        keyboard = Keyboard("no")
        # run_assembly_do looks for Stata before it asks. A stand-in path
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
                if name == "set_merge_keep":
                    args = {"step": 2, "keep": "1 3"}
                with redirect_stdout(io.StringIO()):
                    answer = dispatch(name, args)
                self.assertNotEqual(rc.PREP_STAGE_REPLY, answer, name)
                self.assertNotIn("unknown tool", answer, name)
                self.assertNotIn("tool " + name + " failed", answer, name)
                if name in ("set_duplicate_rules",
                            "set_duplicate_bucket_ruling"):
                    self.assertIn("Nothing changed", answer, name)
                elif name in prep_tools.GATED_NAMES:
                    self.assertIn("did not confirm", answer, name)
        self.assertEqual(len(prep_tools.GATED_NAMES) - 2,
                         len(keyboard.prompts))

    def test_the_prep_prompt_names_the_tables_and_the_rules(self):
        """CHANGED (2026-09-18, key report). The phrase "sampling and
        household identification" came from the paragraph that said a
        characteristic of the person is refused in code. That paragraph
        is gone, because the code only flags such a column. The prompt
        now carries key_columns.describe_rule(prep_chat=True), so the
        test looks for its first sentence and for its flags and blocks,
        and checks that the old refusal is not claimed any more."""
        note = rc.prep_stage_note()
        for phrase in ("dataset classification", "assembly plan",
                       "a sampling or an identification variable",
                       "A flag never stops a column", "BLOCKS.",
                       "fixed rule", "MEASURE BEFORE YOU PROPOSE",
                       "m:m", "typed yes"):
            self.assertIn(phrase.lower(), note.lower(), phrase)
        self.assertIn(key_columns.describe_rule(prep_chat=True), note)
        self.assertNotIn("is never a key column: sex, age", note)
        self.assertNotIn("refused in code", note)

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
        # CHANGED (2026-09-19): the prep reports are in prep_dir.
        tools, dispatch = rc.build_tools(
            cls.built["out"], None, survey_root=cls.built["survey"],
            stage="prep", prep_dir=cls.built["out"])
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
    """A column with fractional values can never enter a key, and the
    chat enforces exactly the rule key_columns.py states. A
    characteristic of the person carries a flag, which never stops a
    column. The tests here use wage and income, whose values have a
    fractional part."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))
        # CHANGED (2026-09-19): the prep reports are in prep_dir.
        _, dispatch = rc.build_tools(
            cls.built["out"], None, survey_root=cls.built["survey"],
            stage="prep", prep_dir=cls.built["out"])
        cls.chat = SimpleNamespace(dispatch=dispatch)
        cls.reader = key_tools.DatasetReader(cls.built["stata"])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_measure_key_refuses_a_characteristic_of_the_person(self):
        for dataset, column in (("persons_jan.dta", "wage"),
                                ("hh.dta", "income")):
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
                allowed = key_tools.decide_column(self.reader, dataset,
                                                  column).allowed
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
        # CHANGED (2026-09-19): the prep reports are in prep_dir.
        return rc.build_tools(self.out, None,
                              survey_root=self.built["survey"], stage=stage,
                              prep_dir=self.out)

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
                           "key": ["hhid", "wage"]})
        self.assertIn("wage is refused as a key column of persons_jan.dta",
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

    def test_a_declined_stata_run_writes_no_dataset(self):
        """CHANGED. This declined run_assembly, the pandas run. It now
        declines run_assembly_do: Stata does not start, nothing on disk
        changes, and no dataset appears in the Work folder."""
        from unittest import mock

        with redirect_stdout(io.StringIO()):
            self.prep.write_assembly_do(confirm=Keyboard("yes"))
        before = snapshot(self.out)
        exe = stata_for(Path(self._tmp.name) / "fake")
        with redirect_stdout(io.StringIO()), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value=exe):
            answer = self.prep.run_assembly_do(confirm=Keyboard("no"))
        self.assertIn("did not confirm", answer)
        self.assertEqual(before, snapshot(self.out))
        self.assertFalse(self.prep.save_path().exists())
        self.assertFalse(stata_exec.scratch_folder(
            self.built["survey"]).exists())

    def test_a_declined_keep_rule_changes_nothing(self):
        before = snapshot(self.out)
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_merge_keep(2, "1 3",
                                              confirm=Keyboard("no"))
        self.assertIn("did not confirm", answer)
        self.assertEqual(before, snapshot(self.out))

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
        # CHANGED (2026-09-19): the prep reports are in prep_dir.
        _, dispatch = rc.build_tools(self.out, None,
                                     survey_root=self.built["survey"],
                                     stage="prep", prep_dir=self.out)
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
        """CHANGED (2026-09-19, one folder for prep). The decline was read
        from data_log.jsonl. The prep agent records it in its own log,
        prep_log.jsonl, in the prep folder, and the assertion reads that
        file."""
        with redirect_stdout(io.StringIO()):
            self.prep.set_assembly_step("drop", "hh.dta",
                                        confirm=Keyboard("no"))
        text = (self.out / "prep_log.jsonl").read_text()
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
        """CHANGED (2026-09-19, every U dataset needs a join). The second
        roster was in left_out. A U dataset is never left out now: its
        join does not fit the running master, so it is in no_join, and
        the plan is incomplete. Setting its join on hhid is still m:m,
        and the chat still refuses it before it asks."""
        self.build(fixtures.build_two_rosters, "TWO_2026_LFS_V01_M",
                   fixtures.TWO_ROSTERS_ANSWER)
        plan = plan_on_disk(self.out)
        left_out = [gone["dataset"] for gone in plan["no_join"]]
        self.assertTrue(left_out, "the fixture must leave one roster "
                                  "without a join")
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
        """key_tools.cardinality_word and the plan's own placement must give
        the same word for the same pair of measurements.

        CHANGED. prep_tools.cardinality_of read the pandas run and is
        gone. The count walk of the chat, assembly.measure_plan, names a
        step with key_tools.cardinality_word, so that is the word held to
        _decide_merge here.

        CHANGED (2026-09-19, the key agent decides each merge).
        _decide_merge is gone: the plan places the joins the key agent
        submitted with key_agent.place_joins. The test holds that
        function to cardinality_word: a join is placed with the same
        word, and a join the word calls m:m does not fit."""
        for master_unique in (True, False):
            for using_unique in (True, False):
                mine = key_tools.cardinality_word(master_unique,
                                                  using_unique)
                join = {"from_dataset": "hh.dta",
                        "master_columns": ["hhid"], "columns": ["hhid"],
                        "cardinality": mine,
                        "measured": {"unique_a": master_unique,
                                     "unique_b": using_unique}}
                placed, misfits = key_agent.place_joins(
                    {"persons.dta": join}, {}, ["hh.dta"], ["hhid"],
                    master_unique)
                if mine == "m:m":
                    self.assertEqual([], placed)
                    self.assertIn("m:m", misfits["persons.dta"]["reason"])
                else:
                    self.assertEqual([("persons.dta", mine)], placed)

    def test_the_panel_shows_the_measured_plan_before_the_question(self):
        self.build()
        keyboard = Keyboard("no")
        screen = io.StringIO()
        with redirect_stdout(screen):
            self.prep.set_assembly_step("drop", "hh.dta", confirm=keyboard)
        shown = screen.getvalue()
        # CHANGED. "measured on this laptop" became "measured with counts
        # on this laptop": the plan is measured with counts, not run.
        self.assertIn("measured with counts on this laptop", shown)
        self.assertIn("persons_feb.dta", shown)
        self.assertIn("educ.dta", shown)
        self.assertIn("expected _merge == 1, 2, 3: 0, 150, 150", shown)


class TestTheChangeRunAndDoFileAgree(unittest.TestCase):
    """After a change the agent made, the plan, assembly.do and the Stata
    run are the same plan.

    CHANGED. The class ran run_assembly, the pandas run, and compared the
    Python dataset. It now writes assembly.do, sets the keep rule, and
    runs assembly.do in Stata: real Stata when it is installed, the fake
    otherwise.

    CHANGED (the flow, not an assertion). A check run now comes before
    set_merge_keep. A keep rule typed before Stata counted its step no
    longer reaches a save, so the old flow ended in a check run. The
    assertions are the same."""

    @classmethod
    def setUpClass(cls):
        from unittest import mock

        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name))
        cls.out = cls.built["out"]
        cls.prep = prep_tools.PrepTools(cls.built["survey"],
                                        metadata_dir=cls.out)
        exe = stata_for(Path(cls._tmp.name) / "fake")
        with redirect_stdout(io.StringIO()), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value=exe):
            cls.changed = cls.prep.set_assembly_step(
                "drop", "hh.dta", confirm=Keyboard("yes"))
            cls.wrote = cls.prep.write_assembly_do(confirm=Keyboard("yes"))
            cls.checked = cls.prep.run_assembly_do(confirm=Keyboard("yes"))
            cls.kept = cls.prep.set_merge_keep(2, "1 3",
                                               confirm=Keyboard("yes"))
            cls.ran = cls.prep.run_assembly_do(confirm=Keyboard("yes"))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def plan(self):
        return plan_on_disk(self.out)

    def test_the_change_went_in(self):
        """CHANGED (2026-09-19, every U dataset needs a join). A dropped
        dataset was in left_out. A relevant dataset is never left out
        now: a person who drops it marks it not relevant (X), with that
        reason, in the plan and in the classification."""
        self.assertIn("changed:", self.changed)
        blob = self.plan()
        self.assertNotIn("hh.dta", [s["input"] for s in blob["steps"]])
        self.assertEqual([], blob["left_out"])
        self.assertIn("hh.dta",
                      [g["dataset"] for g in blob["not_relevant"]])
        table = json.loads((self.out / "dataset-classification.json")
                           .read_text())
        row = next(r for r in table["rows"] if r["dataset"] == "hh.dta")
        self.assertEqual("X", row["position"])

    def test_the_fingerprints_are_one_fingerprint(self):
        """CHANGED. The assembled_fingerprint of the pandas dataset is
        gone. The final Stata run carries the plan's fingerprint."""
        blob = self.plan()
        stamp = blob["prep_chat"]
        self.assertEqual(stamp["plan_fingerprint"],
                         stamp["do_file_fingerprint"])
        self.assertEqual(stamp["plan_fingerprint"],
                         blob["stata"]["final_run"]["plan_fingerprint"])
        self.assertEqual(stamp["plan_fingerprint"],
                         prep_tools.fingerprint(prep_tools.plan_of(blob)))

    def test_the_do_file_is_the_do_file_of_the_plan_on_disk(self):
        """CHANGED. The third argument was the reports folder, where the
        pandas run saved. It is the durable Work folder, where Stata
        saves."""
        blob = self.plan()
        expected = assembly.do_file_text(
            prep_tools.plan_of(blob), self.prep.stata_dir,
            self.prep.save_path().parent, str(blob["survey"]))
        written = (self.out / assembly.DO_NAME).read_text()
        # The header carries the time it was written, so compare the body.
        self.assertEqual(expected.split("\n", 6)[6], written.split("\n", 6)[6])
        self.assertIn("keep if inlist(_merge, 1, 3)", written)

    def test_the_do_file_names_every_step_in_order(self):
        written = (self.out / assembly.DO_NAME).read_text()
        commands = [line for line in written.splitlines()
                    if line.startswith(("use ", "append ", "merge "))]
        self.assertFalse([line for line in commands if "hh.dta" in line],
                         "the dropped dataset must not be a command")
        places = [written.index(step["input"])
                  for step in self.plan()["steps"]]
        self.assertEqual(places, sorted(places))

    def test_stata_saved_the_dataset_in_the_durable_work_folder(self):
        """CHANGED. This was test_the_assembled_dataset_holds_what_the_
        run_measured, on the pandas dataset. Stata saved the dataset now,
        and the answer and the report carry Stata's counts."""
        blob = self.plan()
        self.assertEqual("assembled", blob["status"])
        self.assertEqual(str(self.prep.save_path()), blob["saved"])
        self.assertTrue(self.prep.save_path().is_file())
        self.assertIn("_merge == 3: 300", self.ran)
        self.assertIn(f"saved: {self.prep.save_path()}", self.ran)

    @unittest.skipUnless(REAL_STATA, "Stata is not installed here")
    def test_the_saved_dataset_holds_what_stata_counted(self):
        import pandas as pd

        blob = self.plan()
        frame = pd.read_stata(self.prep.save_path())
        final = blob["stata"]["final_run"]["final"]
        self.assertEqual(final["rows"], len(frame))
        self.assertEqual(final["columns"], len(frame.columns))
        # hh.dta was dropped, so its own columns are not in the dataset.
        self.assertNotIn("hh_size", frame.columns)


class TestAChangeMakesTheOtherFilesStale(unittest.TestCase):
    """A plan that changed after the do-file was written says so."""

    def test_a_later_change_marks_the_do_file_and_the_counts_stale(self):
        """CHANGED. The dataset the check read as fresh was the pandas
        dataset of the prep run. Now the do-file, Stata's counts and
        Stata's dataset are fresh after the Stata run, and all three
        read stale after a change.

        CHANGED (the flow, not an assertion). A check run now comes before
        the two set_merge_keep calls, because a keep rule typed before
        Stata counted its step no longer reaches a save."""
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp))
            prep = prep_tools.PrepTools(built["survey"],
                                        metadata_dir=built["out"])
            exe = stata_for(Path(tmp) / "fake",
                            {"master_rows": 150, "final": [300, 17]})
            with redirect_stdout(io.StringIO()), \
                    mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                      return_value=exe):
                prep.write_assembly_do(confirm=Keyboard("yes"))
                prep.run_assembly_do(confirm=Keyboard("yes"))
                prep.set_merge_keep(2, "1 3", confirm=Keyboard("yes"))
                prep.set_merge_keep(3, "1 3", confirm=Keyboard("yes"))
                prep.run_assembly_do(confirm=Keyboard("yes"))
            fresh = json.loads(prep.read_assembly_plan()
                               .split("\n", 1)[1].rsplit("\n", 1)[0])
            self.assertTrue(fresh["assembly_do_matches_the_plan"])
            self.assertTrue(fresh["stata_counts_match_the_plan"])
            self.assertTrue(fresh["assembled_dataset_matches_the_plan"])
            with redirect_stdout(io.StringIO()):
                prep.set_assembly_step("drop", "hh.dta",
                                       confirm=Keyboard("yes"))
            stale = json.loads(prep.read_assembly_plan()
                               .split("\n", 1)[1].rsplit("\n", 1)[0])
            self.assertFalse(stale["assembly_do_matches_the_plan"])
            self.assertFalse(stale["stata_counts_match_the_plan"])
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
        # CHANGED (2026-09-19): the prep reports are in prep_dir.
        _, dispatch = rc.build_tools(
            cls.out, None, survey_root=cls.built["survey"], stage="prep",
            prep_dir=cls.out)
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
        # CHANGED. run_assembly, the pandas run, became set_merge_keep and
        # run_assembly_do. The fake Stata plants a data listing that holds
        # both sentinels in its log, and neither may leave it.
        from unittest import mock

        script = dict(NO_HH_COUNTS, listing=[
            ". list in 1/1", "     +--------------------------+",
            f"  1. | {fixtures.SENTINEL_TEXT} {fixtures.SENTINEL_NUMBER} |",
            "     +--------------------------+",
            f"{fixtures.SENTINEL_TEXT} {fixtures.SENTINEL_NUMBER}"])
        exe = str(stata_fakes.fake_exe(Path(self._tmp.name) / "fake",
                                       script))
        with redirect_stdout(screen), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value=exe):
            parts.append(prep.set_assembly_step("drop", "hh.dta",
                                                confirm=keyboard))
            parts.append(prep.write_assembly_do(confirm=keyboard))
            parts.append(prep.run_assembly_do(confirm=keyboard))
            parts.append(prep.set_merge_keep(2, "1 3", confirm=keyboard))
            parts.append(prep.run_assembly_do(confirm=keyboard))
        log = stata_exec.scratch_folder(self.built["survey"])
        self.assertTrue(any(fixtures.SENTINEL_TEXT in path.read_text()
                            for path in log.glob("*.log")),
                        "the fake must plant the listing, or this proves "
                        "nothing")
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

            # The agent opens only with a team name, the one model route.
            # The test sets one; the chat process itself is a fake.
            # CHANGED (2026-09-18, no workbook): the "no step may run"
            # guard sat on build_the_profiles, the first step, which is
            # gone. It sits on the readiness gate now.
            # CHANGED (2026-10-01, one readiness rule): the gate now calls
            # decide_readiness, so the guard covers it too. The owner:
            # "That should be the same mechanism for the harmonization-prep
            # to know im ready for prep". The guard is stronger, not weaker.
            with mock.patch.object(prep_run.subprocess, "run", fake_run), \
                    mock.patch.object(prep_run, "detect_model_backend",
                                      return_value="wb_gateway"), \
                    mock.patch.object(prep_run, "last_check_state",
                                      side_effect=AssertionError(
                                          "no step may run")), \
                    mock.patch.object(prep_run, "decide_readiness",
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
        # ASSERTION CHANGED (2026-09-18, second round): it required "Two
        # tools do send values", which was false, because read_document
        # and search_document send the rows of a .csv. The box now names
        # those two, and the false sentence must be absent.
        # ASSERTION CHANGED (2026-09-18, preview_rows stays). d408cfe made
        # this assertNotIn("preview_rows"), because the tool was taken
        # out. The owner keeps the tool, so the box must name it again,
        # as it did at 0a1fccc.
        self.assertIn("preview_rows", text)
        self.assertNotIn("Two tools do send values", text)
        self.assertNotIn("No tool shows the rows", " ".join(text.split()))
        self.assertIn("tabulate_column", text)
        self.assertIn("profile_dataset", text)
        self.assertIn("read_document", text)
        self.assertIn("search_document", text)
        self.assertIn("describe_dataset", text)
        self.assertIn("value_shapes", text)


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

    def test_the_run_panel_promises_only_what_the_run_does(self):
        """CHANGED. This held run_assembly's panel, the pandas run, to not
        promising the do-file. run_assembly_do now: its panel says it
        runs assembly.do in Stata, and while a merge has no keep rule it
        says the run is a check run that saves no dataset."""
        from unittest import mock

        with redirect_stdout(io.StringIO()):
            self.prep.write_assembly_do(confirm=Keyboard("yes"))
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value="/no/stata/needed"):
            shown = self.panel_of(
                lambda kb: self.prep.run_assembly_do(confirm=kb))
        self.assertIn("RUN assembly.do IN STATA as a check run", shown)
        self.assertIn("This run saves no dataset", shown)
        self.assertIn("no keep rule yet, so this is a check run", shown)
        self.assertNotIn("SAVE", shown)

    def test_the_final_run_panel_names_the_durable_save(self):
        """CHANGED. This held the step's own panel to "written either
        way", from assembly.confirm_lines, which is gone. The panel of the
        final Stata run names the one file it writes, in the durable Work
        folder, and says Python writes no dataset."""
        plan = prep_tools.plan_of(plan_on_disk(self.out))
        text = "\n".join(assembly.stata_run_lines(
            plan, self.out / assembly.DO_NAME, "x",
            save_path=self.prep.save_path()))
        self.assertIn(f"Stata saves the assembled dataset to "
                      f"{self.prep.save_path()}.", text)
        self.assertIn("Python writes no dataset", text)

    def test_a_stale_do_file_is_refused_and_left_alone(self):
        """CHANGED. The run used to be the pandas run, which left the
        do-file alone. run_assembly_do now refuses a do-file the plan has
        moved past, asks nothing, and leaves it as it was."""
        from unittest import mock

        with redirect_stdout(io.StringIO()):
            self.prep.write_assembly_do(confirm=Keyboard("yes"))
        before = (self.out / assembly.DO_NAME).read_text()
        keyboard = Keyboard("yes")
        with redirect_stdout(io.StringIO()), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value="/no/stata/needed"):
            self.prep.set_assembly_step("set_key", "educ.dta",
                                        key=["pid", "hhid", "month"],
                                        confirm=Keyboard("yes"))
            answer = self.prep.run_assembly_do(confirm=keyboard)
        self.assertIn("no longer matches the assembly plan", answer)
        self.assertEqual([], keyboard.prompts)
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
        # what the person approved. CHANGED (2026-09-19): the record is in
        # the prep log, prep_log.jsonl, where it was in data_log.jsonl.
        entries = [json.loads(line) for line
                   in (self.out / "prep_log.jsonl").read_text().splitlines()]
        last = [e for e in entries
                if e.get("kind") == "assembly_plan_changed"][-1]
        self.assertEqual(0, last["steps"])
        self.assertEqual(len(frame), last["measured_rows"])

    def test_the_master_alone_is_a_one_dataset_plan(self):
        """NEW (2026-10-01, build P1). The owner's go-ahead: "Yes! please
        prioritize that one... thats super important". A drop that
        leaves the master alone gives a one-dataset plan. Its status is
        planned, where it was no_plan, and the do-file saves the master
        as the assembled dataset."""
        with redirect_stdout(io.StringIO()):
            for name in ("educ.dta", "hh.dta", "persons_feb.dta"):
                self.prep.set_assembly_step("drop", name,
                                            confirm=Keyboard("yes"))
            self.prep.write_assembly_do(confirm=Keyboard("yes"))
        plan = plan_on_disk(self.out)
        self.assertEqual("planned", plan["status"])
        self.assertEqual([], plan["steps"])
        self.assertTrue(assembly.one_dataset(plan))
        text = (self.out / assembly.DO_NAME).read_text()
        self.assertIn("* " + assembly.ONE_DATASET, text)
        self.assertIn(assembly.stata_run.FINAL_SAVE, text)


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
        """CHANGED. The count was the pandas run's duplicates_on_the_key.
        The chat now counts the repeated key combinations on the raw
        files, with counts only, and says the number in its answer."""
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step("set_key", "persons_feb.dta",
                                                 key=["hhid", "pid"],
                                                 confirm=Keyboard("yes"))
            self.assertIn("changed:", answer)
        blob = plan_on_disk(self.out)
        step = next(s for s in blob["steps"]
                    if s["input"] == "persons_feb.dta")
        self.assertEqual(["hhid", "pid"], step["key"])
        self.assertEqual(["hhid", "pid"], blob["append_key"])
        # The truth, counted here from the two raw files.
        reader = self.prep.reader()
        import pandas as pd

        both = pd.concat([reader.frame("persons_jan.dta"),
                          reader.frame("persons_feb.dta")],
                         ignore_index=True, sort=False)
        truth = key_tools.measure_frame(both, step["key"])
        self.assertEqual(int(truth["duplicates"]),
                         int(step["duplicates_on_the_key"]))
        self.assertIn(f"After the appends, {int(truth['duplicates'])} row(s) "
                      "repeat the key hhid pid.", answer)
        self.assertTrue(int(truth["duplicates"]) > 0,
                        "the fixture must make this key repeat, or the "
                        "test proves nothing")

    def test_the_deeper_key_still_measures_zero(self):
        """The other direction: the key the plan already had repeats no
        row, and the count stays 0 after it is set again by hand.

        CHANGED. The 0 was read from the pandas run; it is the chat's own
        count on the raw files now."""
        with redirect_stdout(io.StringIO()):
            answer = self.prep.set_assembly_step(
                "set_key", "persons_feb.dta", key=["hhid", "pid", "month"],
                confirm=Keyboard("yes"))
        blob = plan_on_disk(self.out)
        step = next(s for s in blob["steps"]
                    if s["input"] == "persons_feb.dta")
        self.assertEqual(["hhid", "pid", "month"], step["key"])
        self.assertEqual(["hhid", "pid", "month"], blob["append_key"])
        self.assertEqual(0, int(step["duplicates_on_the_key"]))
        self.assertNotIn("repeat the key", answer)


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
