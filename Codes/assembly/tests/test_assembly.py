"""Tests for the assembly step: the plan, the do-file, Stata, the screen.

No model and no network. The classification comes from a fake adapter and
the key agent from a scripted fake runner, so every test exercises the
real master rule, the real key tools and the real do-file writer.

Python plans and Stata merges. No test here merges in Python. Two Statas
answer the do-file:

- The fake in ``stata_fakes`` writes the log real Stata would write, with
  the counts the test scripted. The screen, the keep questions and the
  save path are tested against it on every machine.
- Real Stata runs the do-file in the classes marked ``needs_stata``. They
  prove the data: the rows, the matches, the padded keys and the filled
  columns that the old pandas run used to prove. They are skipped on a
  machine without Stata.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import classification_fixtures as one_fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402

STATA = stata_exec.find_stata_exe()
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")

# The counts real Stata wrote for the four-dataset fixture on 2026-09-18,
# with every row kept. The fake repeats them, so the screen tests read
# the numbers a real run gives.
FOUR_COUNTS = {
    "master_rows": 150,
    "counts": {"1": {"APPEND": 150, "ROWS": 300},
               "2": {"MERGE1": 50, "MERGE2": 0, "MERGE3": 250, "ROWS": 300,
                     "KEPT": 300},
               "3": {"MERGE1": 0, "MERGE2": 0, "MERGE3": 300, "ROWS": 300,
                     "KEPT": 300}},
    "final": [300, 17],
}


class FakeOutcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    """Answers the classification from a script and counts its calls."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    def classify(self, packet):
        self.calls += 1
        return FakeOutcome(json.loads(json.dumps(self.answer)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class RecordingUI:
    """Stands in for Codes/readiness/ui.py and keeps what it was told."""

    def __init__(self):
        self.tables: list[tuple] = []
        self.notes: list[tuple] = []
        self.lines: list[str] = []

    def step(self, title):
        self.lines.append(f"step: {title}")

    def flat_table(self, columns, rows, justify=None, title=None):
        self.tables.append((list(columns), rows, justify, title))

    def footnotes(self, title, notes):
        self.notes.append((title, list(notes)))

    def styled(self, text, style="", wrap=True):
        self.lines.append(text)


class Typist:
    """A fake person who types the given answers, one per question."""

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""


class Yes:
    """A fake typed yes that keeps every panel it was shown."""

    def __init__(self, *answers: bool):
        self.answers = list(answers)
        self.panels: list[list[str]] = []

    def __call__(self, lines) -> bool:
        self.panels.append(list(lines))
        return self.answers.pop(0) if self.answers else True


def assemble(root: Path, builder, master_folder: str, answer: dict, *,
             stata=None, keeps=(), yes=None, order=None,
             out: Path | None = None, ui=None, joins=None, typist=None):
    """Build a survey, classify it, find its keys, plan it, run Stata.

    ``stata`` is None (Stata does not run), "real", or a script dict for
    the in-process fake. ``keeps`` are the keep rules the person types.
    ``typist`` is a Typist the test keeps, to read the keep questions it
    was asked; without it a new one types ``keeps``.
    Returns (result, out, stata folder).
    """
    survey = builder(root)
    stata_dir = survey / master_folder / "Data" / "Stata"
    out = out or (root / f"out-{survey.name}")
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata_dir)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(answer))
    reader = key_tools.DatasetReader(stata_dir)
    session = key_agent.KeySession(reader, reader.names())
    runner = fakes.GreedySearch(session, order=order, joins=joins)
    if stata == "real":
        runner_stata = stata_run.GuardedStata(survey, STATA,
                                              stata_dir=stata_dir)
    elif isinstance(stata, dict):
        runner_stata = stata_fakes.InProcessStata(root / "fake-stata", stata)
    else:
        runner_stata = stata
    with contextlib.redirect_stdout(io.StringIO()):
        result = assembly.run(survey.name, stata_dir, out, classification,
                              runner, records=records,
                              confirm=yes or Yes(),
                              ask=typist or Typist(*keeps),
                              stata=runner_stata, reader=reader,
                              session=session, ui=ui or RecordingUI())
    return result, out, stata_dir


def saved_frame(result: dict):
    frame, _ = key_tools._read_dta(Path(result["saved"]))
    return frame


def commands(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("*")]


# ---------------------------------------------------------------------------
# the plan
# ---------------------------------------------------------------------------


class TestThePlan(unittest.TestCase):
    """The four-dataset survey: one append pair, one clean merge, one
    merge with unmatched rows."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, cls.stata = assemble(
            Path(cls._tmp.name), fixtures.build, fixtures.MASTER_FOLDER,
            fixtures.CLASSIFICATION_ANSWER)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def step(self, name: str) -> dict:
        return next(s for s in self.result["steps"] if s["input"] == name)

    def test_the_master_is_the_one_the_classification_chose(self):
        self.assertEqual("persons_jan.dta", self.result["master"])
        self.assertEqual(["hhid", "pid"], self.result["master_key"])

    def test_the_appends_come_before_the_merges(self):
        operations = [s["operation"] for s in self.result["steps"]]
        self.assertEqual(["append", "merge", "merge"], operations)

    def test_the_key_widens_with_the_period_column_after_the_append(self):
        """Two month slices of one file are each unique on the household
        and the person, and after the append they are not. Without the
        month column the plan would claim a 1:1 merge that is really
        m:1."""
        self.assertEqual("month", self.result["shared_period_column"])
        self.assertEqual(["hhid", "pid", "month"], self.result["append_key"])

    def test_the_cardinality_comes_from_the_keys(self):
        self.assertEqual("1:1", self.step("educ.dta")["expected"])
        self.assertEqual("m:1", self.step("hh.dta")["expected"])
        self.assertEqual("person", self.step("educ.dta")["level"])
        self.assertEqual("household", self.step("hh.dta")["level"])

    def test_the_merge_key_is_what_the_two_keys_share(self):
        self.assertEqual(["hhid", "pid", "month"],
                         self.step("educ.dta")["key"])
        self.assertEqual(["hhid"], self.step("hh.dta")["key"])

    def test_nothing_is_left_out_of_this_plan(self):
        self.assertEqual([], self.result["left_out"])

    def test_each_merge_carries_the_counts_measure_link_expects(self):
        """NEW. The plan keeps what measure_link expects of each merge,
        between the master file and the using file. Counts only."""
        self.assertEqual({"measured_between": "persons_jan.dta",
                          "merge1": 25, "merge2": 0, "merge3": 125,
                          "cardinality": "m:1"},
                         self.step("hh.dta")["expected_counts"])
        self.assertIsNone(self.step("persons_feb.dta").get("expected_counts"))

    def test_without_stata_the_plan_is_planned_and_nothing_is_saved(self):
        """CHANGED. This was test_the_run_measured_every_step, which read
        the pandas run. There is no pandas run. Without a Stata runner the
        step writes the plan and the do-file and saves nothing."""
        self.assertEqual("planned", self.result["status"])
        self.assertEqual("no_stata", self.result["stata"]["status"])
        self.assertEqual("", self.result["saved"])
        self.assertNotIn("run", self.result)


# ---------------------------------------------------------------------------
# the do-file
# ---------------------------------------------------------------------------


class TestTheDoFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, cls.stata = assemble(
            Path(cls._tmp.name), fixtures.build, fixtures.MASTER_FOLDER,
            fixtures.CLASSIFICATION_ANSWER)
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_do_file_text_matches_the_steps(self):
        """Same steps, same order, same keys. The master is opened, the
        slice appended, the household file and the education file
        merged, and the dataset saved last."""
        # CHANGED (2026-09-19, the template's locals). The raw files were
        # read through `raw' and the save named `out'. They are read
        # through the template's path_in_stata, and the save names
        # "`path_prep'/assembly". The order and the steps are the same.
        wanted = ['use "`path_in_stata\'/persons_jan.dta", clear',
                  'append using "`path_in_stata\'/persons_feb.dta"',
                  'merge m:1 hhid using "`path_in_stata\'/hh.dta"',
                  'merge 1:1 hhid pid month using '
                  '"`path_in_stata\'/educ.dta"',
                  'save "`path_prep\'/assembly/assembled.dta", replace']
        found = commands(self.text)
        for line in wanted:
            self.assertIn(line, found)
        self.assertEqual([found.index(line) for line in wanted],
                         sorted(found.index(line) for line in wanted))
        self.assertEqual('save "`path_prep\'/assembly/assembled.dta", '
                         'replace', found[-1])

    def test_every_step_has_a_comment_that_says_what_it_does(self):
        for step in self.result["steps"]:
            with self.subTest(step=step["n"]):
                self.assertIn(f"* Step {step['n']}.", self.text)
                self.assertIn(step["input"], self.text)

    def test_each_merge_writes_its_three_counts_and_its_rows(self):
        """CHANGED. This was test_the_merge_reads_its_own_result, which
        asked for "tabulate _merge" twice. The do-file now writes each
        _merge count on a GLD_STEP line the pipeline reads back, and
        tabulate is gone."""
        for number in (2, 3):
            for side in (1, 2, 3):
                self.assertIn(f"quietly count if _merge == {side}\n"
                              f'display "GLD_STEP {number} MERGE{side} " '
                              'string(r(N), "%20.0f")', self.text)
            self.assertIn(f'display "GLD_STEP {number} ROWS "', self.text)
            self.assertIn(f'display "GLD_STEP {number} KEPT "', self.text)
        self.assertIn('display "GLD_STEP 1 APPEND " '
                      'string(_N - `gld_rows\', "%20.0f")', self.text)
        self.assertIn('display "GLD_MASTER ROWS "', self.text)
        self.assertIn('display "GLD_FINAL ROWS "', self.text)
        self.assertNotIn("tabulate _merge", self.text)
        self.assertEqual(2, self.text.count("drop _merge"))

    def test_the_counts_come_before_the_keep_rule_and_drop_merge_after(self):
        at = self.text.index('display "GLD_STEP 2 MERGE3 "')
        self.assertLess(at, self.text.index(
            "* No keep rule is chosen for step 2 yet"))
        self.assertLess(self.text.index(
            "* No keep rule is chosen for step 2 yet"),
            self.text.index("drop _merge"))

    def test_no_keep_line_before_a_person_typed_one(self):
        self.assertNotIn("keep if inlist", self.text)

    def test_the_widened_key_is_said_where_it_happens(self):
        self.assertIn("After the appends the key of the master is hhid pid "
                      "month.", self.text)

    def test_the_guard_accepts_the_do_file_once_the_final_save_is_out(self):
        code, refusal = stata_run.code_to_run(self.text)
        self.assertEqual("", refusal)
        # CHANGED (2026-09-19): the final save names `path_prep', where it
        # named `out'.
        self.assertNotIn("save \"`path_prep'", code)
        self.assertEqual([], stata_exec.lint(code))


# ---------------------------------------------------------------------------
# the keep rule
# ---------------------------------------------------------------------------


class TestTheKeepRule(unittest.TestCase):
    """What a person types after each merge, both directions."""

    def test_the_four_forms_are_accepted_in_any_order(self):
        for typed, wanted in (("3", (3,)), ("1 3", (1, 3)), ("3 1", (1, 3)),
                              ("1,3", (1, 3)), (" 2, 3 ", (2, 3)),
                              ("3 2", (2, 3)), ("1 2 3", (1, 2, 3)),
                              ("3,2,1", (1, 2, 3)), ("2 , 1 , 3", (1, 2, 3))):
            with self.subTest(typed=typed):
                self.assertEqual(wanted, assembly.parse_keep(typed))

    def test_everything_else_is_refused(self):
        for typed in ("", "   ", "1", "2", "1 2", "4", "0 3", "3 3",
                      "1 3 3", "yes", "keep 3", "1;3", "1-3", "13", "all",
                      None):
            with self.subTest(typed=typed):
                self.assertIsNone(assembly.parse_keep(typed))

    def test_the_keep_line_follows_the_merge_and_drop_merge_follows_it(self):
        step = {"n": 2, "operation": "merge", "input": "hh.dta",
                "key": ["hhid"], "expected": "m:1", "fixes": [],
                "reason": "its key is hhid", "keep": [1, 3]}
        lines = assembly._do_step(step)
        text = "\n".join(lines)
        self.assertIn("* The keep rule of step 2, typed by the person: 1 3.",
                      text)
        keep_at = lines.index("keep if inlist(_merge, 1, 3)")
        self.assertEqual("drop _merge", lines[keep_at + 1])
        self.assertLess(lines.index('display "GLD_STEP 2 ROWS " '
                                    'string(_N, "%20.0f")'), keep_at)
        self.assertEqual('display "GLD_STEP 2 KEPT " string(_N, "%20.0f")',
                         lines[keep_at + 2])

    def test_an_m1_join_to_a_lookup_suggests_1_3(self):
        step = {"n": 1, "operation": "merge", "input": "isic.dta",
                "expected": "m:1"}
        keep, why = assembly.suggest_keep(step, {"isic.dta":
                                                 "industry_lookup"})
        self.assertEqual((1, 3), keep)
        self.assertIn("keeps every survey row", why)

    def test_a_1m_join_suggests_every_row(self):
        step = {"n": 1, "operation": "merge", "input": "persons.dta",
                "expected": "1:m"}
        self.assertEqual((1, 2, 3), assembly.suggest_keep(step, {})[0])

    def test_an_invalid_answer_is_asked_again_once_then_stops(self):
        step = {"n": 1, "operation": "merge", "input": "hh.dta",
                "key": ["hhid"], "expected": "m:1"}
        counts = {"merge1": 5, "merge2": 0, "merge3": 95}
        for answers, wanted, asked in ((("1 3",), (1, 3), 1),
                                       (("x", "3"), (3,), 2),
                                       (("", ""), None, 2),
                                       (("1", "2 3 4", "3"), None, 2)):
            with self.subTest(answers=answers):
                typist = Typist(*answers)
                said: list[str] = []
                got = assembly.ask_keep(step, counts, {}, typist, said.append)
                self.assertEqual(wanted, got)
                self.assertEqual(asked, len(typist.prompts))
                self.assertIn("Suggested: 1 3.", "\n".join(said))
                self.assertIn("_merge == 1:  5", "\n".join(said))

    def test_no_keyboard_is_no_answer(self):
        def ask(prompt):
            raise EOFError
        step = {"n": 1, "operation": "merge", "input": "hh.dta",
                "key": ["hhid"], "expected": "m:1"}
        self.assertIsNone(assembly.ask_keep(step, {}, {}, ask,
                                            lambda line: None))


# ---------------------------------------------------------------------------
# the log
# ---------------------------------------------------------------------------


LOG_WITH_A_LISTING = """
. use "`raw'/persons_jan.dta", clear

. list in 1/2

     +-----------------------------------+
     | hhid   pid   note                 |
     |-----------------------------------|
  1. | 1001     1   SENTINEL_LEAK 424242 |
  2. | GLD_STEP 1 MERGE1 424242          |
     +-----------------------------------+

. display "GLD_MASTER ROWS " string(_N, "%20.0f")
GLD_MASTER ROWS 150

. display "GLD_STEP 1 BEGIN"
GLD_STEP 1 BEGIN

. merge m:1 hhid using "`raw'/hh.dta"
. display "GLD_STEP 1 MERGE1 " string(r(N), "%20.0f")
GLD_STEP 1 MERGE1 50
GLD_STEP 1 MERGE2 0
GLD_STEP 1 MERGE3 250
GLD_STEP 1 ROWS 300
GLD_STEP 1 KEPT 300
  GLD_STEP 1 MERGE1 424242
SENTINEL_LEAK 424242
GLD_STEP 1 MERGE1 424242 SENTINEL_LEAK
GLD_FINAL ROWS 300 COLUMNS 17
"""


class TestTheLogParser(unittest.TestCase):
    """The parser reads the GLD lines and nothing else."""

    def test_the_counts_are_read(self):
        parsed = stata_run.parse_log(LOG_WITH_A_LISTING)
        self.assertEqual(150, parsed["master_rows"])
        self.assertEqual({1: {"merge1": 50, "merge2": 0, "merge3": 250,
                              "rows": 300, "kept": 300}}, parsed["steps"])
        self.assertEqual({"rows": 300, "columns": 17}, parsed["final"])
        self.assertEqual([], parsed["r_codes"])

    def test_a_data_row_never_leaves_the_log(self):
        """A sentinel sits in a listing, in an indented copy of a marker,
        on a bare line and after a marker. None of them is read."""
        parsed = stata_run.parse_log(LOG_WITH_A_LISTING)
        text = json.dumps(parsed)
        self.assertNotIn("424242", text)
        self.assertNotIn("SENTINEL", text)

    def test_the_error_lines_skip_a_listing_above_the_code(self):
        log = "\n".join([". list in 1/1", "  +--------------------+",
                         "  | name       wage    |",
                         "  | SENTINEL_ADJ 999777 |", "r(9);",
                         "variable hhid not found", "r(111);"])
        lines = stata_run.error_lines(log)
        self.assertNotIn("SENTINEL_ADJ", " ".join(lines))
        self.assertIn("r(9);", lines)
        self.assertIn("variable hhid not found", lines)

    def test_a_message_over_several_lines_gives_its_first_line(self):
        """Stata's r(106) message runs over four lines. The first one
        names the column; the last one says nothing about it."""
        log = "\n".join([". merge 1:m hhid using x",
                         "variable region is double in master but str5 in "
                         "using data",
                         "    You could specify merge's force option to "
                         "ignore this numeric/string",
                         "    mismatch.  The using variable would then be "
                         "treated as if it contained",
                         "    numeric missing value.", "r(106);", "",
                         "end of do-file", "r(106);"])
        self.assertEqual(["variable region is double in master but str5 in "
                          "using data", "r(106);"],
                         stata_run.error_lines(log))

    def test_a_key_that_is_not_unique_is_named_with_its_side(self):
        log = "\n".join(['display "GLD_STEP 2 BEGIN"', "GLD_STEP 2 BEGIN",
                         ". merge m:1 cwd using x",
                         "variable cwd does not uniquely identify "
                         "observations in the using data", "r(459);"])
        parsed = stata_run.parse_log(log)
        self.assertEqual({"columns": ["cwd"], "side": "using"},
                         parsed["not_unique"])
        self.assertEqual(2, parsed["last_step"])
        self.assertEqual([459], parsed["r_codes"])


# ---------------------------------------------------------------------------
# Stata, with the fake: the questions, the screen, the save path
# ---------------------------------------------------------------------------


class TestTheStataRun(unittest.TestCase):
    """The check run, the typed keep rules and the final run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def run_it(self, keeps=("1 3", "3"), yes=None, script=None):
        self.fake = stata_fakes.InProcessStata(self.root / "fake",
                                               script or FOUR_COUNTS)
        return assemble(self.root, fixtures.build, fixtures.MASTER_FOLDER,
                        fixtures.CLASSIFICATION_ANSWER, stata=self.fake,
                        keeps=keeps, yes=yes)

    def test_two_typed_yes_two_runs_and_the_keep_rules_in_the_do_file(self):
        yes = Yes(True, True)
        result, out, _ = self.run_it(yes=yes)
        self.assertEqual(2, len(yes.panels))
        self.assertIn("check run", yes.panels[0][0])
        self.assertIn("SAVE", yes.panels[1][0])
        self.assertEqual(2, len(self.fake.codes))
        self.assertIsNone(self.fake.saves[0])
        self.assertNotIn("keep if inlist", self.fake.codes[0])
        self.assertIn("keep if inlist(_merge, 1, 3)", self.fake.codes[1])
        self.assertIn("keep if inlist(_merge, 3)", self.fake.codes[1])
        text = Path(result["do_file"]).read_text()
        self.assertIn("keep if inlist(_merge, 1, 3)", text)
        self.assertEqual("assembled", result["status"])
        self.assertEqual([1, 3], result["steps"][1]["keep"])
        self.assertEqual([3], result["steps"][2]["keep"])

    def test_the_check_run_saves_nothing_and_the_final_run_saves_once(self):
        result, _, _ = self.run_it()
        check = result["stata"]["check_run"]
        final = result["stata"]["final_run"]
        self.assertFalse(check["saves"])
        self.assertEqual("", check["saved"])
        self.assertTrue(final["saves"])
        self.assertEqual(Path(self.fake.saves[1]),
                         stata_run.durable_save_dir(self.root
                                                    / fixtures.SURVEY_NAME)
                         / assembly.DATA_NAME)

    def test_a_declined_check_run_runs_nothing(self):
        result, _, _ = self.run_it(yes=Yes(False))
        self.assertEqual([], self.fake.codes)
        self.assertEqual("planned", result["status"])
        self.assertEqual("declined", result["stata"]["status"])

    def test_a_declined_final_run_keeps_the_typed_rules(self):
        result, _, _ = self.run_it(yes=Yes(True, False))
        self.assertEqual(1, len(self.fake.codes))
        self.assertEqual("keep_chosen", result["status"])
        self.assertIn("keep if inlist(_merge, 3)",
                      Path(result["do_file"]).read_text())

    def test_two_invalid_answers_stop_without_saving(self):
        result, _, _ = self.run_it(keeps=("1 3", "", "4"))
        self.assertEqual(1, len(self.fake.codes))
        self.assertEqual("keep_not_chosen", result["status"])
        self.assertEqual(3, result["stata"]["stopped_at_step"])
        self.assertEqual("", result["saved"])
        self.assertIsNone(result["stata"]["final_run"])
        text = Path(result["do_file"]).read_text()
        self.assertIn("keep if inlist(_merge, 1, 3)", text)
        self.assertIn("No keep rule is chosen for step 3", text)

    def test_a_key_that_is_not_unique_gives_the_r459_sentence(self):
        script = dict(FOUR_COUNTS, fail_at=2, fail_code=459,
                      fail_message="variable hhid does not uniquely identify "
                                   "observations in the using data")
        result, _, _ = self.run_it(script=script)
        self.assertEqual("stata_failed", result["status"])
        self.assertEqual(1, len(self.fake.codes), "a failed check run asked "
                                                  "for a keep rule")
        wanted = ("Stata stopped at step 2 (merge hh.dta) with r(459): the "
                  "key is not unique in hh.dta, so the merge is not "
                  "appropriate.")
        self.assertIn(wanted, result["errors"][-1])
        row = next(r for r in result["rows"] if r["input"] == "hh.dta")
        self.assertEqual("FAILED", row["rows_after"])
        self.assertIn(wanted, result["notes"][row["note"] - 1])
        later = next(r for r in result["rows"] if r["input"] == "educ.dta")
        self.assertEqual("not run", later["rows_after"])
        self.assertIn("Stata stopped at step 2", result["review_reason"])

    def test_the_master_side_is_named_when_the_master_repeats_the_key(self):
        plan = {"master": "persons.dta",
                "steps": [{"n": 1, "operation": "append",
                           "input": "p2.dta"},
                          {"n": 2, "operation": "merge", "input": "hh.dta",
                           "key": ["hhid"], "expected": "1:1"}]}
        outcome = {"ok": False, "r_codes": [459], "last_step": 2,
                   "not_unique": {"columns": ["hhid"], "side": "master"}}
        self.assertIn("the key is not unique in the master, persons.dta as "
                      "the steps before step 2 leave it, so the merge is not "
                      "appropriate", assembly.failure_sentence(plan, outcome))

    def test_the_counts_reach_the_table_the_json_and_the_markdown(self):
        result, out, _ = self.run_it()
        rows = {row["input"]: row for row in result["rows"]}
        self.assertEqual(("50", "0", "250", "300", "1 3"),
                         (rows["hh.dta"]["merge1"], rows["hh.dta"]["merge2"],
                          rows["hh.dta"]["merge3"],
                          rows["hh.dta"]["rows_after"],
                          rows["hh.dta"]["keep"]))
        self.assertEqual(("-", "-", "-", "300", "-"),
                         (rows["persons_feb.dta"]["merge1"],
                          rows["persons_feb.dta"]["merge2"],
                          rows["persons_feb.dta"]["merge3"],
                          rows["persons_feb.dta"]["rows_after"],
                          rows["persons_feb.dta"]["keep"]))
        self.assertEqual("150", rows["persons_jan.dta"]["rows_after"])
        data = json.loads((out / assembly.JSON_NAME).read_text())
        self.assertEqual(result["rows"], data["rows"])
        self.assertEqual(50, assembly.run_counts(
            data["stata"]["final_run"], 2)["merge1"])
        self.assertEqual({"2": [1, 3], "3": [3]},
                         data["stata"]["final_run"]["keeps"])
        markdown = (out / assembly.MD_NAME).read_text()
        self.assertIn("| _merge==1 | _merge==2 | _merge==3 | rows after | "
                      "keep | note |", markdown)
        self.assertIn("| 50 | 0 | 250 | 300 | 1 3 |", markdown)

    def test_the_screen_shows_the_check_run_before_the_questions(self):
        """CHANGED (2026-09-19, the duplicate step). The check run was the
        second table, right after the uniqueness table. The joins now come
        after the duplicate step and have their own table, so the check
        run is the third table: the uniqueness table, the joins table,
        then the check run."""
        ui = RecordingUI()
        self.fake = stata_fakes.InProcessStata(self.root / "fake",
                                               FOUR_COUNTS)
        assemble(self.root, fixtures.build, fixtures.MASTER_FOLDER,
                 fixtures.CLASSIFICATION_ANSWER, stata=self.fake,
                 keeps=("1 3", "3"), ui=ui)
        self.assertEqual(assembly.UNIQUE_ID_COLUMNS, ui.tables[0][0])
        self.assertEqual(assembly.JOIN_COLUMNS, ui.tables[1][0])
        columns, cells, _, _ = ui.tables[2]
        self.assertEqual(["step", "operation", "input", "key", "_merge==1",
                          "_merge==2", "_merge==3", "rows after", "keep",
                          "note"], columns)
        self.assertEqual(["not set", "not set"],
                         [row[8] for row in cells if row[1] == "merge"])


class TestTheSavePath(unittest.TestCase):
    """Stata saves in the survey's REAL Work folder, never on an alias."""

    def test_the_save_is_the_durable_path_even_when_prep_runs_on_an_alias(self):
        """The reports go to ``out``, which stands for the short drive
        alias here: a link to the durable folder under another name. The
        do-file and Stata's save still name the durable folder."""
        # CHANGED (2026-09-19, one folder for prep and the template's
        # locals). The alias stood for Work/harmonization-readiness and the
        # reports went to alias/metadata. It stands for the prep folder,
        # Work/harmonization-prep, and the reports go to the alias itself.
        # The do-file named the save folder in `local out'. It names the
        # prep folder in the template-style path_prep, read back here the
        # way Stata expands it.
        import template_locals  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            durable = root / fixtures.SURVEY_NAME / "Work" / \
                "harmonization-prep"
            alias = root / "Y"
            durable.mkdir(parents=True)
            os.symlink(durable, alias)
            fake = stata_fakes.InProcessStata(root / "fake", FOUR_COUNTS)
            result, out, _ = assemble(root, lambda r: fixtures.build(r),
                                      fixtures.MASTER_FOLDER,
                                      fixtures.CLASSIFICATION_ANSWER,
                                      stata=fake, keeps=("1 3", "1 3"),
                                      out=alias)
            text = Path(result["do_file"]).read_text()
            wanted = stata_run.durable_save_dir(root / fixtures.SURVEY_NAME)
            self.assertEqual(wanted, durable.resolve() / "assembly")
            found, problem = template_locals.folders(text)
            self.assertEqual("", problem)
            self.assertEqual(wanted.parent.as_posix(), found["path_prep"])
            self.assertNotIn(alias.as_posix(), text)
            self.assertEqual(wanted / assembly.DATA_NAME, Path(fake.saves[1]))
            self.assertNotIn("/Y/", str(fake.saves[1]))
            self.assertEqual(str(wanted), result["save_dir"])

    def test_the_guard_refuses_a_save_outside_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = fixtures.build(Path(tmp))
            for bad in (Path(tmp) / "elsewhere" / "x.dta",
                        survey / "Work" / "x.csv", Path("x.dta"),
                        survey / fixtures.MASTER_FOLDER / "Data" / "x.dta"):
                with self.subTest(bad=str(bad)):
                    with self.assertRaises(ValueError):
                        stata_exec.run_guarded(survey, "display 1\n",
                                               "/no/stata", save_to=bad)

    def test_the_two_folder_names_are_one_name(self):
        """CHANGED (2026-09-19, one folder for prep). The save folder sat
        in the readiness folder, run_readiness.OUT_DIRNAME. It sits in the
        prep folder, prep_paths.PREP_DIRNAME, which the prep command
        names too."""
        import prep_paths  # noqa: PLC0415
        import run_harmonization_prep as prep  # noqa: PLC0415

        self.assertEqual(prep_paths.PREP_DIRNAME, stata_run.SAVE_FOLDERS[0])
        self.assertEqual(prep.PREP_DIRNAME, stata_run.SAVE_FOLDERS[0])
        self.assertEqual(prep.ASSEMBLY_SAVE_FOLDER,
                         stata_run.SAVE_FOLDERS[1])


# ---------------------------------------------------------------------------
# the screen by exception, with the fake's real counts
# ---------------------------------------------------------------------------


class TestTheScreenByException(unittest.TestCase):
    """A note means a person has to look. A step with nothing wrong says
    nothing at all."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.result, cls.out, _ = assemble(
            root, fixtures.build, fixtures.MASTER_FOLDER,
            fixtures.CLASSIFICATION_ANSWER,
            stata=FOUR_COUNTS, keeps=("1 3", "1 3"))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def row(self, name: str) -> dict:
        return next(r for r in self.result["rows"] if r["input"] == name)

    def test_a_clean_merge_gets_no_note(self):
        self.assertEqual(0, self.row("educ.dta")["note"])
        self.assertEqual("0", self.row("educ.dta")["merge1"])

    def test_unmatched_rows_are_in_the_cells_and_need_no_note(self):
        """CHANGED. This was test_a_merge_with_unmatched_rows_gets_a_note.
        The three _merge counts now stand in their own cells, so the 50
        rows of the master with no match in hh.dta are read there, and a
        note that repeats them is gone."""
        row = self.row("hh.dta")
        self.assertEqual("50", row["merge1"])
        self.assertEqual(0, row["note"])
        self.assertIn("1 merge(s) with unmatched rows",
                      self.result["review_reason"])

    def test_the_append_of_a_clean_pair_gets_no_note(self):
        self.assertEqual(0, self.row("persons_feb.dta")["note"])

    def test_the_table_has_the_ten_columns_in_order(self):
        """CHANGED. The table had six columns: step, operation, input,
        key, result, note. The owner asked for the three _merge counts,
        the rows after and the keep rule in their own columns."""
        screen = RecordingUI()
        assembly.render(self.result, screen)
        columns, rows, justify, _ = screen.tables[0]
        self.assertEqual(["step", "operation", "input", "key", "_merge==1",
                          "_merge==2", "_merge==3", "rows after", "keep",
                          "note"], columns)
        self.assertEqual(4, len(rows))
        self.assertEqual("right", justify["note"])
        self.assertEqual("right", justify["_merge==1"])

    def test_the_master_is_named_above_the_table_and_in_row_zero(self):
        screen = RecordingUI()
        assembly.render(self.result, screen)
        self.assertTrue(any("persons_jan.dta" in line
                            for line in screen.lines))
        _, rows, _, _ = screen.tables[0]
        self.assertEqual(["0", "master"], rows[0][:2])
        self.assertTrue(any("saved the assembled dataset" in line
                            for line in screen.lines))

    def test_the_real_ui_prints_the_table(self):
        """Against Codes/readiness/ui.py itself, in plain mode."""
        import ui  # noqa: PLC0415

        ui.force_plain()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            assembly.render(self.result, ui)
        text = buffer.getvalue()
        for word in ("step", "operation", "_merge==1", "_merge==2",
                     "_merge==3", "rows after", "keep", "persons_feb.dta",
                     "educ.dta", "hh.dta", "250", "1 3"):
            self.assertIn(word, text)

    def test_a_count_that_differs_from_the_plan_gets_a_note(self):
        """No append comes first, so the running master is the master
        file, and measure_link's numbers describe the step."""
        plan = {"master": "hh.dta", "period_order_read": True,
                "steps": [{"n": 1, "operation": "merge",
                           "input": "persons.dta", "key": ["hhid"],
                           "expected": "1:m", "fixes": [],
                           "expected_counts": {
                               "measured_between": "hh.dta", "merge1": 0,
                               "merge2": 0, "merge3": 40,
                               "cardinality": "1:m"}}],
                "left_out": []}
        same = {"ok": True, "steps": [{"n": 1, "merge1": 0, "merge2": 0,
                                       "merge3": 40, "rows": 40}]}
        other = {"ok": True, "steps": [{"n": 1, "merge1": 3, "merge2": 0,
                                        "merge3": 37, "rows": 40}]}
        _, notes = assembly.screen(plan, same, [])
        self.assertEqual([], notes)
        _, notes = assembly.screen(plan, other, [])
        self.assertIn("Stata's counts differ from what the plan expected. "
                      "Stata counted 3, 0 and 37 row(s)", notes[0])
        self.assertIn("expected 0, 0 and 40", notes[0])

    def test_after_an_append_the_counts_are_not_compared(self):
        """The plan measured hh.dta against January alone, and Stata
        merged it onto January and February. The numbers differ by
        design, and a note would send a person looking for nothing."""
        self.assertEqual([], assembly.differs_from_expected(
            {name: self.result[name] for name in
             ("master", "steps", "left_out")},
            assembly.last_outcome(self.result)))


# ---------------------------------------------------------------------------
# real Stata: the data the old pandas run used to prove
# ---------------------------------------------------------------------------


@needs_stata
class TestTheFourDatasetsInStata(unittest.TestCase):
    """NEW. Real Stata runs the do-file of the four-dataset survey."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.yes = Yes()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build, fixtures.MASTER_FOLDER,
            fixtures.CLASSIFICATION_ANSWER, stata="real",
            keeps=("1 3", "1 3"), yes=cls.yes)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_stata_counted_every_step(self):
        """CHANGED. These numbers were test_the_run_measured_every_step,
        read from the pandas run. Stata counts the same: 150 rows added,
        250 matched and 50 master rows without a household, 300 matched
        education rows."""
        check = self.result["stata"]["check_run"]
        self.assertTrue(check["ok"], check)
        self.assertEqual(150, check["master_rows"])
        self.assertEqual(150, assembly.run_counts(check, 1)["added"])
        self.assertEqual({"n": 2, "merge1": 50, "merge2": 0, "merge3": 250,
                          "rows": 300, "kept": 300},
                         assembly.run_counts(check, 2))
        self.assertEqual(300, assembly.run_counts(check, 3)["merge3"])

    def test_stata_saved_300_rows_in_the_durable_work_folder(self):
        self.assertEqual("assembled", self.result["status"])
        path = Path(self.result["saved"])
        self.assertEqual(stata_run.durable_save_dir(
            Path(self._tmp.name) / fixtures.SURVEY_NAME)
            / assembly.DATA_NAME, path)
        frame = saved_frame(self.result)
        self.assertEqual(300, len(frame))
        for column in ("hhid", "pid", "month", "educy", "region"):
            self.assertIn(column, list(frame.columns))
        self.assertNotIn("_merge", list(frame.columns))

    def test_the_final_run_reports_rows_and_columns(self):
        final = self.result["stata"]["final_run"]
        frame = saved_frame(self.result)
        self.assertEqual({"rows": len(frame), "columns": len(frame.columns)},
                         final["final"])


@needs_stata
class TestThePeriodOrder(unittest.TestCase):
    def test_the_append_runs_in_period_order_and_not_by_file_name(self):
        """By the alphabet the files are april, february, january. By the
        period they are january, february, april. An append that follows
        the file name puts April's rows in front of January's.

        CHANGED. The row count 450 was read from the pandas run. It is
        read from the dataset Stata saved, and the month order of its
        rows is checked too."""
        with tempfile.TemporaryDirectory() as tmp:
            result, _, _ = assemble(Path(tmp), fixtures.build_three_slices,
                                    "SLI_2026_LFS_V01_M",
                                    fixtures.SLICE_ANSWER, stata="real")
            frame = saved_frame(result)
        self.assertEqual("persons_january.dta", result["master"])
        self.assertEqual(["persons_february.dta", "persons_april.dta"],
                         [s["input"] for s in result["steps"]])
        self.assertTrue(result["period_order_read"])
        self.assertEqual(450, len(frame))
        months = [int(m) for m in frame["month"]]
        self.assertEqual(sorted(months), months)


@needs_stata
class TestTheTypeMismatch(unittest.TestCase):
    """A code held as text on one side and as a number on the other
    matches nothing, and the merge reports every row unmatched while the
    data is perfectly fine."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_type_mismatch,
            "TYP_2026_LFS_V01_M", fixtures.TYPE_MISMATCH_ANSWER,
            stata="real", keeps=("3",))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_mismatch_is_found_before_anything_runs(self):
        fix = self.result["steps"][0]["fixes"][0]
        self.assertEqual("hhid", fix["column"])
        self.assertTrue(fix["type_mismatch"])
        self.assertTrue(fix["leading_zero_mismatch"])
        self.assertEqual(0, fix["distinct_values_shared"])
        self.assertEqual(20, fix["distinct_values_shared_as_text"])

    def test_stata_fixes_it_and_the_merge_matches(self):
        """CHANGED. The counts were read from the pandas run. Stata's own
        counts say the same: 40 matched, none unmatched."""
        counts = assembly.run_counts(self.result["stata"]["final_run"], 1)
        self.assertEqual((0, 0, 40), (counts["merge1"], counts["merge2"],
                                      counts["merge3"]))

    def test_the_note_says_what_was_fixed_and_what_stata_matched(self):
        note = self.result["notes"][self.result["rows"][1]["note"] - 1]
        self.assertIn("hhid", note)
        self.assertIn("text on one side and a number on the other", note)
        self.assertIn("leading zeros", note)
        self.assertIn("Stata then matched 40 row(s).", note)

    def test_the_do_file_makes_both_sides_text_before_the_merge(self):
        text = Path(self.result["do_file"]).read_text()
        self.assertIn("tempfile using1", text)
        self.assertIn("tostring hhid, replace format(%05.0f)", text)
        self.assertIn('merge 1:m hhid using "`using1\'"', text)


@needs_stata
class TestASecondJoinOnAPaddedKey(unittest.TestCase):
    """Three files on one key column. The first join makes the master
    text and pads it to five digits. The second join meets that padded
    master with the same code held as a number."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_zero_padded,
            "ZER_2026_LFS_V01_M", fixtures.ZERO_PADDED_ANSWER,
            stata="real", keeps=("1 3", "1 2 3"))
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_master_is_the_numeric_file_and_the_order_is_fixed(self):
        self.assertEqual("dwell.dta", self.result["master"])
        self.assertEqual(["hh.dta", "persons.dta"],
                         [s["input"] for s in self.result["steps"]])

    def test_the_second_join_matches_every_row(self):
        """CHANGED. Read from Stata's counts, not from the pandas run."""
        counts = assembly.run_counts(self.result["stata"]["final_run"], 2)
        self.assertEqual((0, 0, 40), (counts["merge1"], counts["merge2"],
                                      counts["merge3"]))
        self.assertEqual(40, counts["kept"])

    def test_the_plan_carries_the_fix_into_the_later_step(self):
        second = self.result["steps"][1]
        self.assertEqual(["hhid"], [f["column"] for f in second["fixes"]])
        self.assertEqual(5, second["fixes"][0]["width"])
        self.assertTrue(second["fixes"][0]["carried"])

    def test_the_do_file_pads_the_key_on_the_later_step_too(self):
        """Each step writes the block twice, once for the using file and
        once for the master. Two steps make four."""
        self.assertEqual(4, self.text.count(
            "tostring hhid, replace format(%05.0f)"))
        self.assertIn('merge 1:m hhid using "`using2\'"', self.text)

    def test_the_do_file_pads_a_side_that_is_text_already(self):
        self.assertIn('replace hhid = string(real(hhid), "%05.0f") '
                      "if real(hhid) < .", self.text)

    def test_the_saved_dataset_keeps_the_padded_key(self):
        frame = saved_frame(self.result)
        self.assertEqual(40, len(frame))
        self.assertEqual("01001", sorted(frame["hhid"].astype(str))[0])

    def test_a_stale_width_inside_a_planned_fix_is_raised(self):
        class Reader:
            def columns(self, name):
                return [("hhid", "Household identifier")]

        steps = [{"n": 1, "operation": "merge", "input": "hh.dta",
                  "key": ["hhid"],
                  "fixes": [{"column": "hhid", "type_mismatch": True,
                             "leading_zero_mismatch": True, "width": 5}]},
                 {"n": 2, "operation": "merge", "input": "persons.dta",
                  "key": ["hhid"],
                  "fixes": [{"column": "hhid", "type_mismatch": True,
                             "leading_zero_mismatch": False, "width": 0}]}]
        assembly._carry_fixes(steps, Reader())
        self.assertEqual(5, steps[1]["fixes"][0]["width"])

    def test_the_note_of_the_later_step_says_where_the_fix_came_from(self):
        row = next(r for r in self.result["rows"]
                   if r["input"] == "persons.dta")
        note = self.result["notes"][row["note"] - 1]
        self.assertIn("An earlier step made the key column hhid text", note)
        self.assertIn("Stata then matched 40 row(s).", note)


class TestTheFixNoteComesFromStata(unittest.TestCase):
    """The plan compares two FILES before anything runs. How many values
    line up in that comparison is not how many rows the join matched."""

    def step(self) -> dict:
        return {"n": 1, "operation": "merge", "input": "hh.dta",
                "key": ["hhid"], "expected": "m:1",
                "fixes": [{"column": "hhid", "type_mismatch": True,
                           "leading_zero_mismatch": False, "width": 0,
                           "distinct_values_shared": 0,
                           "distinct_values_shared_as_text": 20}]}

    def plan(self) -> dict:
        return {"master": "p.dta", "steps": [self.step()]}

    def test_the_note_reports_the_rows_stata_matched(self):
        """CHANGED. The note said "The join then matched 0 row(s)." from
        the pandas run. It now says what Stata's _merge == 3 count was."""
        outcome = {"ok": True, "steps": [{"n": 1, "merge1": 20, "merge2": 40,
                                          "merge3": 0, "rows": 60}]}
        said = assembly._step_sentences(self.plan(), self.step(), outcome,
                                        None)
        self.assertIn("Stata then matched 0 row(s).", said[0])
        self.assertNotIn("20 distinct value(s)", " ".join(said))

    def test_a_step_stata_has_not_run_says_so(self):
        """CHANGED. "The plan was not run." became "Stata has not run
        this step yet.", because Stata is what runs it now."""
        said = assembly._step_sentences(self.plan(), self.step(), None, None)
        self.assertIn("Stata has not run this step yet.", said[0])
        self.assertIn("the two files hold 20 distinct value(s) of hhid in "
                      "common", said[0])


class TestTheCardinalityTheDataHolds(unittest.TestCase):
    """build_plan reads the measured unique flag and not only the column
    sets. Stata refuses a merge 1:1 whose master repeats a key, so a plan
    that names 1:1 there writes a do-file that stops with an error."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_duplicated_master,
            "DUM_2026_LFS_V01_M", fixtures.DUPLICATED_MASTER_ANSWER,
            order={"people.dta": ["hhid"]},
            stata="real" if STATA else None, keeps=("1 3",))
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_master_keeps_duplicates_after_its_best_key(self):
        record = next(k for k in self.result["keys"]
                      if k["dataset"] == "people.dta")
        self.assertEqual("people.dta", self.result["master"])
        self.assertFalse(record["unique"])
        self.assertEqual(40, record["duplicates"])

    def test_the_step_is_planned_m1_and_not_1to1(self):
        step = self.result["steps"][0]
        self.assertEqual("hh.dta", step["input"])
        self.assertEqual("m:1", step["expected"])

    def test_the_do_file_carries_a_merge_stata_accepts(self):
        # CHANGED (2026-09-19, the template's locals): the raw files are
        # read through the GLD template's path_in_stata, where they were
        # read through `raw'.
        self.assertIn('use "`path_in_stata\'/hh.dta", clear', self.text)
        self.assertIn('merge m:1 hhid using "`using1\'"', self.text)
        self.assertNotIn("merge 1:1", self.text)

    @needs_stata
    def test_stata_accepts_the_merge_and_matches_every_row(self):
        """CHANGED. This was test_the_run_holds_the_cardinality_the_plan_
        named, read from the pandas run. Stata now proves it: the m:1
        merge runs without r(459) and matches 60 rows."""
        counts = assembly.run_counts(self.result["stata"]["final_run"], 1)
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual(60, counts["merge3"])


class TestADatasetThatCannotBeJoined(unittest.TestCase):
    """CHANGED (2026-09-19, every U dataset needs a join). The class held a
    dataset the plan LEFT OUT. A U dataset is never left out now: it has a
    join that the key agent submitted and the code measured, or the plan
    is incomplete and names it with the measured reason. The scripted
    agent keys hh.dta on region alone and offers one join, hhid = region,
    which shares no value with the master. The assertions on "left out"
    became assertions on "no join", and the plan is incomplete.

    CHANGED (2026-10-29, a dataset with no join is left out). An
    incomplete plan stopped Stata. A U dataset with no join is now left
    out with its measured reason, and Stata assembles the others. The
    status is the status of a plan Stata may run ("planned" here, with no
    Stata), the screen row says "left out", and the do-file names the
    dataset at its top and saves the others."""

    JOINS = {"hh.dta": [{"master_columns": ["hhid"], "columns": ["region"],
                         "reason": "a join a careless model might try"}]}

    def test_it_has_no_join_and_the_plan_says_why(self):
        """hh.dta is given only region to key on and one join that is
        refused. The plan says so rather than joining on a column that
        matches nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            result, out, _ = assemble(
                Path(tmp), fixtures.build, fixtures.MASTER_FOLDER,
                fixtures.CLASSIFICATION_ANSWER,
                order={"hh.dta": ["region"]}, joins=self.JOINS)
            markdown = (out / assembly.MD_NAME).read_text()
        self.assertEqual(["educ.dta"],
                         [s["input"] for s in result["steps"]
                          if s["operation"] == "merge"])
        self.assertEqual([], result["left_out"])
        missing = result["no_join"]
        self.assertEqual(["hh.dta"], [g["dataset"] for g in missing])
        self.assertEqual("no_join", missing[0]["status"])
        self.assertIn("hhid = region", missing[0]["reason"])
        self.assertIn("m:m", missing[0]["reason"])
        self.assertIn("0 distinct combination(s) are on both sides",
                      missing[0]["reason"])
        self.assertEqual("planned", result["status"])
        row = next(r for r in result["rows"] if r["input"] == "hh.dta")
        self.assertEqual("left out", row["operation"])
        self.assertTrue(row["note"])
        self.assertIn("hh.dta is left out: it has no join to the master",
                      result["notes"][row["note"] - 1])
        self.assertIn("1 dataset(s) left out with no join: hh.dta",
                      markdown)
        self.assertIn("**NO JOIN, left out**", markdown)

    def test_the_do_file_says_which_dataset_has_no_join(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _, _ = assemble(
                Path(tmp), fixtures.build, fixtures.MASTER_FOLDER,
                fixtures.CLASSIFICATION_ANSWER,
                order={"hh.dta": ["region"]}, joins=self.JOINS)
            text = Path(result["do_file"]).read_text()
        # CHANGED (2026-10-29): the line was "* NO JOIN. hh.dta has no
        # join to the master", near the end. It is at the top now.
        self.assertIn("* This file leaves 1 dataset(s) out, because each "
                      "has no join to the master.", text)
        self.assertIn("* hh.dta is left out: it has no join to the master",
                      text)
        # CHANGED (2026-09-19, the template's locals): the raw files are
        # read through the GLD template's path_in_stata, where they were
        # read through `raw'.
        self.assertNotIn('using "`path_in_stata\'/hh.dta"', text)
        # CHANGED (2026-10-29): an incomplete plan saved nothing. The
        # file now saves the other datasets, and hh.dta is never read.
        self.assertNotIn('"`path_in_stata\'/hh.dta"', text)
        self.assertIn(stata_run.FINAL_SAVE, text)


DUPLICATED_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "people.dta", "classification": "labor",
     "concepts": ["wage payment", "area of residence", "household keys"],
     "note": "Three rows per household."}]}


class TestOneDatasetThatKeepsDuplicates(unittest.TestCase):
    """One dataset, and its best key leaves 40 duplicate rows. There is
    no step, so the note rides on the master row.

    CHANGED (2026-10-01, build P1, one-file survey). This class was
    TestWhenNoPlanIsBuilt: a survey of one dataset built no plan. The
    owner's go-ahead: "Yes! please prioritize that one... thats super
    important". The one dataset is now a one-dataset plan: nothing to
    merge, and Stata saves the dataset as the assembled dataset. The
    class runs with no Stata, so the status is planned. The tests that
    read the duplicates did not change."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_duplicated,
            "DUP_2026_LFS_V01_M", DUPLICATED_ANSWER)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_run_builds_a_one_dataset_plan(self):
        """CHANGED (2026-10-01, build P1). This was
        test_the_run_built_no_plan. It asserted the status no_plan and no
        row. The owner's go-ahead: "Yes! please prioritize that one...
        thats super important". The plan now holds the one dataset as the
        master row, with no step and no reason."""
        self.assertEqual("planned", self.result["status"])
        self.assertEqual("no_stata", self.result["stata"]["status"])
        self.assertEqual([], self.result["steps"])
        self.assertEqual("", self.result["reason"])
        self.assertEqual(1, len(self.result["rows"]))
        self.assertEqual(("master", "people.dta"),
                         (self.result["rows"][0]["operation"],
                          self.result["rows"][0]["input"]))
        self.assertTrue(assembly.one_dataset(self.result))

    def test_the_duplicates_that_remain_are_in_the_notes(self):
        self.assertEqual(1, len(self.result["notes"]))
        self.assertIn("keeps 40 duplicate row(s) after the best key",
                      self.result["notes"][0])

    def test_the_note_says_the_duplicates_are_whole_copies(self):
        self.assertIn("Of those, 40 row(s) repeat another row whole.",
                      self.result["notes"][0])

    def test_the_screen_shows_them_under_the_master_row(self):
        """CHANGED (2026-10-01, build P1). This was
        test_the_screen_shows_them_although_there_is_no_table. It asserted
        no table and a "no plan" line. The owner's go-ahead: "Yes! please
        prioritize that one... thats super important". The screen now
        shows one table with the master row, the one-dataset line, and
        the same note of 40 duplicate rows."""
        screen = RecordingUI()
        assembly.render(self.result, screen)
        self.assertEqual(1, len(screen.tables))
        self.assertEqual(1, len(screen.tables[0][1]))
        self.assertEqual(1, len(screen.notes))
        self.assertIn("40 duplicate row(s)", screen.notes[0][1][0])
        self.assertTrue(any(assembly.ONE_DATASET in line
                            for line in screen.lines))
        self.assertFalse(any("no plan" in line for line in screen.lines))

    def test_the_markdown_shows_them_too(self):
        """CHANGED (2026-10-01, build P1). The test asserted "No plan was
        built". The owner's go-ahead: "Yes! please prioritize that one...
        thats super important". The report now says the one-dataset
        sentence. The duplicates stay in it."""
        markdown = (self.out / assembly.MD_NAME).read_text()
        # CHANGED (2026-10-29, the code drops exact copies). The sentence
        # ended "is people.dta.". The 40 duplicates are exact copies, and
        # the code now drops them in Stata with no model call, so the
        # sentence names the duplicate rules.
        self.assertIn("One dataset: nothing to merge. The assembled dataset "
                      "is people.dta, after its duplicate rules.", markdown)
        self.assertNotIn("No plan was built", markdown)
        self.assertIn("keeps 40 duplicate row(s)", markdown)
        self.assertIn("The code dropped 40 exact copies with no model call",
                      markdown)

    def test_the_board_reason_names_what_a_person_must_look_at(self):
        """CHANGED (2026-10-29, the code drops exact copies). The reason
        said "still duplicated after the best key". Every one of the 40
        duplicate rows is an exact copy, so the code drops them with no
        model call, and no duplicate is left for a person to look at. The
        do-file drops them with "duplicates drop", and the master's key
        after the rules is unique."""
        self.assertNotIn("still duplicated after the best key",
                         self.result["review_reason"])
        entry = self.result["duplicate_rules"][0]
        self.assertEqual("people.dta", entry["dataset"])
        self.assertTrue(entry["by_code"])
        self.assertEqual([{"rule": "drop_exact"}], entry["rules"])
        self.assertEqual(40, entry["steps"][0]["rows_dropped"])
        self.assertEqual(0, entry["duplicates_after"])
        self.assertIn("duplicates drop",
                      Path(self.result["do_file"]).read_text())

    def test_the_evidence_of_every_dataset_reaches_the_notes(self):
        plan = {"master": "hh.dta", "steps": [], "left_out": [],
                "period_order_read": True, "reason": "no key was found"}
        keys = [{"dataset": "hh.dta", "key": [], "duplicates": 0,
                 "status": "no_key_found"},
                {"dataset": "people.dta", "key": ["hhid"], "duplicates": 40,
                 "status": "duplicates_left"}]
        rows, notes = assembly.screen(plan, None, keys)
        self.assertEqual([], rows)
        self.assertEqual(1, len(notes))
        self.assertIn("people.dta keeps 40 duplicate row(s)", notes[0])

    def test_the_do_file_saves_the_one_dataset(self):
        """CHANGED (2026-10-01, build P1). This was
        test_the_do_file_saves_nothing_when_there_is_nothing_to_assemble.
        It asserted no save and the words "nothing to assemble and
        nothing to save". The owner's go-ahead: "Yes! please prioritize
        that one... thats super important". The do-file now saves the one
        dataset as the assembled dataset, with no merge."""
        text = Path(self.result["do_file"]).read_text()
        self.assertIn(stata_run.FINAL_SAVE, text)
        self.assertIn("* " + assembly.ONE_DATASET, text)
        self.assertNotIn("nothing to assemble and nothing to save", text)
        self.assertFalse([line for line in commands(text)
                          if line.startswith("merge ")])
        # CHANGED (2026-09-19, the template's locals): the raw files are
        # read through the GLD template's path_in_stata, where they were
        # read through `raw'.
        self.assertIn('use "`path_in_stata\'/people.dta", clear', text)


class TestTheNoteSaysWhyTheDuplicatesAreThere(unittest.TestCase):
    REASON = ("Of those, 36 row(s) repeat another row whole, and 4 row(s) "
              "have no value in hhno.")

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_explained,
            "EXP_2026_LFS_V01_M", fixtures.EXPLAINED_ANSWER,
            order={"roster.dta": ["psu", "hhno", "line"]})

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_note_carries_the_reason(self):
        self.assertEqual(1, len(self.result["notes"]))
        note = self.result["notes"][0]
        self.assertIn("keeps 40 duplicate row(s) after the best key", note)
        self.assertIn(self.REASON, note)

    def test_the_markdown_carries_it_too(self):
        markdown = (self.out / assembly.MD_NAME).read_text()
        self.assertIn(self.REASON, markdown)

    def test_the_reason_holds_no_value(self):
        self.assertIn(self.REASON, self.result["notes"][0])
        self.assertEqual(36, self.result["keys"][0]["duplicates_explained"][
            "exact_copies"])
        text = json.dumps(self.result, default=str)
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)
        for code in fixtures.EXPLAINED_UNITS:
            self.assertNotIn(str(code), text)

    def test_a_step_whose_using_file_keeps_duplicates_says_why(self):
        """CHANGED. rows[0] was the step. The table now opens with the
        master in row 0, so the step is rows[1]."""
        plan = {"master": "hh.dta", "period_order_read": True,
                "steps": [{"n": 1, "operation": "merge",
                           "input": "people.dta", "key": ["hhid"],
                           "expected": "1:m", "fixes": []}],
                "left_out": []}
        keys = [{"dataset": "hh.dta", "key": ["hhid"], "duplicates": 0},
                {"dataset": "people.dta", "key": ["hhid"], "duplicates": 7,
                 "duplicates_explained": {
                     "exact_copies": 0, "missing_key_collisions": 2,
                     "missing_key_collisions_by_column": {"hhid": 2},
                     "other_collisions": 5}}]
        rows, notes = assembly.screen(plan, None, keys)
        self.assertEqual("master", rows[0]["operation"])
        self.assertEqual(1, rows[1]["note"])
        self.assertIn("people.dta keeps 7 duplicate row(s)", notes[0])
        self.assertIn("Of those, 2 row(s) have no value in hhid, and 5 "
                      "row(s) share the key with a row that differs from "
                      "them.", notes[0])

    def test_a_record_from_before_the_reason_keeps_the_count_alone(self):
        plan = {"master": "hh.dta", "steps": [], "left_out": [],
                "period_order_read": True}
        keys = [{"dataset": "people.dta", "key": ["hhid"], "duplicates": 40,
                 "status": "duplicates_left"},
                {"dataset": "jobs.dta", "key": ["hhid"], "duplicates": 3,
                 "status": "duplicates_left",
                 "duplicates_explained": {"exact_copies": 3}}]
        _, notes = assembly.screen(plan, None, keys)
        self.assertEqual(["people.dta keeps 40 duplicate row(s) after the "
                          "best key the agent could find, hhid. jobs.dta "
                          "keeps 3 duplicate row(s) after the best key the "
                          "agent could find, hhid. Of those, 3 row(s) repeat "
                          "another row whole."], notes)

    def test_a_clean_plan_still_carries_no_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _, _ = assemble(Path(tmp), fixtures.build,
                                    fixtures.MASTER_FOLDER,
                                    fixtures.CLASSIFICATION_ANSWER)
        self.assertTrue(all(k["duplicates_explained"] == {}
                            for k in result["keys"]))
        row = next(r for r in result["rows"] if r["input"] == "educ.dta")
        self.assertEqual(0, row["note"])
        self.assertFalse(any("Of those" in note for note in result["notes"]))


class TestThreeLevelsInOnePlan(unittest.TestCase):
    """A household file, a person roster and a job roster. Every merge is
    decided against the RUNNING master. The truth is 60 rows, one per
    record."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_household_person_job,
            "HPJ_2026_LFS_V01_M", fixtures.HOUSEHOLD_PERSON_JOB_ANSWER,
            stata="real" if STATA else None, keeps=("1 2 3", "1 2 3"))
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def step(self, name: str) -> dict:
        return next(s for s in self.result["steps"] if s["input"] == name)

    def test_the_coarsest_level_is_merged_first(self):
        self.assertEqual("hh.dta", self.result["master"])
        self.assertEqual(["persons.dta", "jobs.dta"],
                         [s["input"] for s in self.result["steps"]])

    def test_each_step_joins_on_the_deepest_key_both_sides_carry(self):
        self.assertEqual(["hhid"], self.step("persons.dta")["key"])
        self.assertEqual(["hhid", "pid"], self.step("jobs.dta")["key"])
        self.assertEqual("1:m", self.step("persons.dta")["expected"])
        self.assertEqual("1:m", self.step("jobs.dta")["expected"])

    @needs_stata
    def test_stata_saves_one_row_per_record(self):
        """CHANGED. 60 rows were read from the pandas run and its saved
        file. Stata's saved file holds the 60 rows now."""
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual(60, len(saved_frame(self.result)))
        self.assertEqual(60, self.result["stata"]["final_run"]["final"]
                         ["rows"])

    @needs_stata
    def test_every_row_carries_the_age_of_the_person_its_pid_names(self):
        frame = saved_frame(self.result)
        wrong = [(int(row["hhid"]), int(row["pid"]), int(row["age"]))
                 for _, row in frame.iterrows()
                 if int(row["age"]) != fixtures.hpj_age(int(row["hhid"]),
                                                        int(row["pid"]))]
        self.assertEqual([], wrong)

    @needs_stata
    def test_the_screen_says_the_60_rows_and_asks_for_nothing(self):
        """CHANGED. The cell said "60 rows now" in the result column. The
        rows after the step have their own column.

        CHANGED (2026-10-29, the rows check after the final run). The
        review reason was empty. The final run saves 60 rows from a
        master of 10 households, and the board now flags any assembled
        dataset with more rows than the master after the appends. The
        two rosters are at a finer level, so their merges stay 1:m, and
        the flag names both steps. The step rows still carry no note.
        Without Stata there is no final run and no flag."""
        row = next(r for r in self.result["rows"] if r["input"] == "jobs.dta")
        self.assertEqual("60", row["rows_after"])
        self.assertEqual(0, row["note"])
        if not STATA:
            self.assertEqual("", self.result["review_reason"])
            return
        self.assertEqual("assembled.dta has 60 rows, 50 more than the "
                         "master after the appends",
                         self.result["review_reason"])
        master = next(r for r in self.result["rows"] if r["step"] == 0)
        note = self.result["notes"][master["note"] - 1]
        self.assertIn("Step 1 (persons.dta) repeats rows of the master. "
                      "Step 2 (jobs.dta) repeats rows of the master.", note)

    def test_the_do_file_merges_on_the_same_keys_in_the_same_order(self):
        # CHANGED (2026-09-19, the template's locals): path_in_stata where
        # it was `raw', and "`path_prep'/assembly" where it was `out'.
        wanted = ['use "`path_in_stata\'/hh.dta", clear',
                  'merge 1:m hhid using "`path_in_stata\'/persons.dta"',
                  'merge 1:m hhid pid using "`path_in_stata\'/jobs.dta"',
                  'save "`path_prep\'/assembly/assembled.dta", replace']
        found = commands(self.text)
        for line in wanted:
            self.assertIn(line, found)
        self.assertEqual([found.index(line) for line in wanted],
                         sorted(found.index(line) for line in wanted))


class TestAStepThatWouldBeManyToMany(unittest.TestCase):
    """Two rosters that do not nest. The second one meets a master that
    already repeats hhid, so its join does not fit the plan.

    CHANGED (2026-09-19, every U dataset needs a join). The second roster
    was LEFT OUT and Stata saved the rest. A U dataset is never left out
    now: the key agent's join of persons.dta, hhid, was measured 1:m
    against hh.dta, but after dwell.dta joins 1:m the running master
    repeats hhid, so the join does not fit. The plan is incomplete, names
    persons.dta with that measured reason, and Stata does not start. The
    assertions on "left out" became assertions on "no join", and the
    Stata test now asserts that nothing is saved at all.

    CHANGED (2026-10-29, a dataset with no join is left out). persons.dta
    has no join, as before, and it is left out with that reason. Stata
    now runs the plan without it and saves the master with dwell.dta.
    The screen row says "left out", and the do-file names persons.dta at
    its top."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_two_rosters,
            "TWO_2026_LFS_V01_M", fixtures.TWO_ROSTERS_ANSWER,
            stata="real" if STATA else None, keeps=("1 2 3",))
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_second_roster_has_no_join_with_its_reason(self):
        self.assertEqual(["dwell.dta"],
                         [s["input"] for s in self.result["steps"]])
        self.assertEqual(["persons.dta"],
                         [g["dataset"] for g in self.result["no_join"]])
        self.assertEqual("join_does_not_fit",
                         self.result["no_join"][0]["status"])
        reason = self.result["no_join"][0]["reason"]
        self.assertIn("m:m", reason)
        self.assertIn("hhid", reason)
        self.assertIn("dwell.dta joined 1:m", reason)

    def test_stata_does_not_start_and_nothing_is_saved(self):
        """An m:m join would have made 120 rows. CHANGED (2026-10-29): the
        test asserted that Stata did not start and saved nothing. Stata
        now saves the master with dwell.dta, and no row or column of
        persons.dta: the m:m join is still never made."""
        if not STATA:
            self.assertEqual("planned", self.result["status"])
            self.assertEqual("", self.result["saved"])
            return
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        self.assertEqual("saved", self.result["stata"]["status"])
        frame = saved_frame(self.result)
        self.assertNotIn("pid", frame.columns)
        self.assertNotIn("age", frame.columns)
        self.assertIn("dwellno", frame.columns)

    def test_the_do_file_holds_no_step_stata_refuses(self):
        self.assertEqual(1, self.text.count("merge 1:m"))
        # CHANGED (2026-09-19, the template's locals): the raw files are
        # read through the GLD template's path_in_stata, where they were
        # read through `raw'.
        self.assertIn('merge 1:m hhid using "`path_in_stata\'/dwell.dta"',
                      self.text)
        # CHANGED (2026-10-29): the line was "* NO JOIN. persons.dta has
        # no join to the master". The do-file names it at its top now.
        self.assertIn("* persons.dta is left out: it has no join to the "
                      "master", self.text)
        self.assertNotIn('using "`path_in_stata\'/persons.dta"', self.text)

    def test_the_screen_and_the_board_say_which_dataset_has_no_join(self):
        row = next(r for r in self.result["rows"]
                   if r["input"] == "persons.dta")
        # CHANGED (2026-10-29): the row said "no join", and the review
        # reason "incomplete: 1 relevant dataset(s) have no join".
        self.assertEqual("left out", row["operation"])
        self.assertIn("m:m", self.result["notes"][row["note"] - 1])
        self.assertIn("1 dataset(s) left out with no join: persons.dta",
                      self.result["review_reason"])

    def test_the_count_walk_refuses_the_m_to_m_step(self):
        """CHANGED. This was test_a_step_that_turns_m_to_m_at_the_join_
        does_not_run, which ran the pandas run. The prep chat now checks
        a changed plan with counts only, and the same step is m:m there."""
        survey = fixtures.build_two_rosters(Path(self._tmp.name) / "again")
        stata = survey / "TWO_2026_LFS_V01_M" / "Data" / "Stata"
        reader = key_tools.DatasetReader(stata)
        plan = {"master": "dwell.dta", "append_key": ["hhid"],
                "master_key": ["hhid"],
                "steps": [{"n": 1, "operation": "merge",
                           "input": "persons.dta", "key": ["hhid"],
                           "expected": "1:m", "fixes": [],
                           "columns_in_both": []}]}
        measured = assembly.measure_plan(plan, reader)
        self.assertEqual(["persons.dta"],
                         [step["input"] for step in measured["m_to_m"]])
        self.assertIn("m:m", measured["m_to_m"][0]["error"])


@needs_stata
class TestTheUsingFilesColumns(unittest.TestCase):
    """A column both files carry, and rows only the using file holds.
    The master's value wins where the master has a row. Where the master
    has no row at all, the using file's value is kept."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_using_only_rows,
            "ONL_2026_LFS_V01_M", fixtures.USING_ONLY_ROWS_ANSWER,
            stata="real", keeps=("1 2 3",))
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_plan_names_the_column_both_files_carry(self):
        self.assertEqual(["region"],
                         self.result["steps"][0]["columns_in_both"])

    def test_a_matched_row_keeps_the_masters_value(self):
        frame = saved_frame(self.result)
        matched = frame[frame["hhid"] < 1001 + fixtures.ONLY_HOUSEHOLDS_IN_HH]
        self.assertEqual(40, len(matched))
        self.assertEqual({float(fixtures.ONLY_MASTER_REGION)},
                         set(matched["region"].astype(float)))

    def test_a_row_only_the_using_file_holds_takes_its_value(self):
        frame = saved_frame(self.result)
        only = frame[frame["hhid"] >= 1001 + fixtures.ONLY_HOUSEHOLDS_IN_HH]
        self.assertEqual(10, len(only))
        self.assertEqual(0, int(frame["region"].isna().sum()))
        self.assertEqual({float(fixtures.ONLY_USING_REGION)},
                         set(only["region"].astype(float)))

    def test_stata_counts_the_rows_only_the_using_file_holds(self):
        """CHANGED. The pandas run counted 10 filled rows. Stata counts
        _merge == 2, and those 10 rows are the rows the fill reaches."""
        counts = assembly.run_counts(self.result["stata"]["final_run"], 1)
        self.assertEqual(10, counts["merge2"])

    def test_the_note_names_the_column(self):
        """CHANGED. The note said how many rows took region from
        persons.dta, a count of the pandas run. The note keeps the rule;
        the count is _merge == 2 in the table."""
        row = self.result["rows"][1]
        note = self.result["notes"][row["note"] - 1]
        self.assertIn("The column region is in both files.", note)
        self.assertIn("takes region from persons.dta", note)

    def test_the_do_file_fills_before_it_drops_merge(self):
        self.assertIn("rename region _u1_region", self.text)
        self.assertIn("replace region = _u1_region if _merge == 2",
                      self.text)
        self.assertIn("drop _u1_region", self.text)
        self.assertLess(self.text.index("replace region = _u1_region"),
                        self.text.index("drop _merge"))


@needs_stata
class TestAColumnBothFilesStoreDifferently(unittest.TestCase):
    """A shared column held as a number here and text there is left
    alone. Stata's merge stops with r(106) on it, so the using file's copy
    is dropped before the merge, and the master keeps its own."""

    def assemble_it(self, master_is_text: bool):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        result, out, _ = assemble(
            Path(tmp.name),
            lambda root: fixtures.build_shared_type_mismatch(
                root, master_is_text=master_is_text),
            "MIX_2026_LFS_V01_M", fixtures.SHARED_TYPE_MISMATCH_ANSWER,
            stata="real", keeps=("1 2 3",))
        return result, saved_frame(result)

    def test_the_plan_leaves_the_column_out_of_the_fill(self):
        for master_is_text in (False, True):
            with self.subTest(master_is_text=master_is_text):
                result, _ = self.assemble_it(master_is_text)
                step = result["steps"][0]
                self.assertEqual([], step["columns_in_both"])
                self.assertEqual(["region"],
                                 [left["column"]
                                  for left in step["columns_not_filled"]])

    def test_the_masters_column_keeps_its_own_type_and_values(self):
        for master_is_text, kept in ((False, float(fixtures.ONLY_MASTER_REGION)),
                                     (True, "north")):
            with self.subTest(master_is_text=master_is_text):
                _, frame = self.assemble_it(master_is_text)
                matched = frame[frame["hhid"]
                                < 1001 + fixtures.ONLY_HOUSEHOLDS_IN_HH]
                self.assertEqual(40, len(matched))
                self.assertEqual({kept}, set(matched["region"]))
                self.assertEqual(master_is_text,
                                 frame["region"].dtype == object)

    def test_the_note_says_why_the_rows_stay_empty(self):
        result, _ = self.assemble_it(False)
        row = result["rows"][1]
        note = result["notes"][row["note"] - 1]
        self.assertIn("The column region is in both files, and the two "
                      "files store it differently", note)
        self.assertIn("stays empty in region", note)

    def test_the_do_file_drops_the_using_copy_before_the_merge(self):
        """CHANGED. The test asked only that the do-file does not rename
        or replace region. Stata then stopped with r(106), which the
        pandas run never showed. The do-file now drops the using file's
        copy before the merge."""
        result, _ = self.assemble_it(False)
        text = Path(result["do_file"]).read_text()
        self.assertNotIn("rename region", text)
        self.assertNotIn("replace region", text)
        self.assertIn("drop region", text)
        self.assertLess(text.index("drop region"), text.index("merge 1:m"))
        self.assertIn("store it differently", text)
        self.assertEqual("assembled", result["status"])


class TestTheBoundary(unittest.TestCase):
    """No data value may reach the model, the JSON, the Markdown or the
    screen. The run here goes through Stata when Stata is installed."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build, fixtures.MASTER_FOLDER,
            fixtures.CLASSIFICATION_ANSWER,
            stata="real" if STATA else FOUR_COUNTS, keeps=("1 3", "1 3"))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def texts(self) -> dict[str, str]:
        import ui  # noqa: PLC0415

        ui.force_plain()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            assembly.render(self.result, ui)
        return {
            "screen": buffer.getvalue(),
            "json": (self.out / assembly.JSON_NAME).read_text(),
            "markdown": (self.out / assembly.MD_NAME).read_text(),
            "do file": (self.out / assembly.DO_NAME).read_text(),
        }

    def test_neither_sentinel_is_anywhere_a_person_or_a_model_reads(self):
        for where, text in self.texts().items():
            with self.subTest(where=where):
                self.assertNotIn(fixtures.SENTINEL_TEXT, text)
                self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)

    def test_the_result_carries_counts_and_names_only(self):
        """CHANGED. The last assertion read that the pandas run held no
        frame. There is no pandas run; the Stata records hold counts.

        CHANGED (2026-09-19, the duplicate step). A Stata record may now
        hold "duplicates": the counts of the GLD_DUP lines of the log,
        the rows each duplicate rule dropped. Counts only, so the list of
        allowed fields grows by that one name."""
        text = json.dumps(self.result, default=str)
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)
        for run in ("check_run", "final_run"):
            record = self.result["stata"][run]
            self.assertTrue(set(record) <= {
                "ok", "saves", "exit", "r_codes", "error_lines", "timed_out",
                "refused", "master_rows", "steps", "final", "not_unique",
                "last_step", "saved", "log", "do_sha256",
                "changed_outside_work", "readonly_applied", "error",
                "plan_fingerprint", "shape_fingerprint", "keeps", "at_utc",
                "duplicates"},
                sorted(record))


class TestTheEdges(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_a_survey_with_no_dataset_asks_no_agent(self):
        out = self.root / "out"
        stata = self.root / "empty"
        stata.mkdir()
        result = assembly.run("EMPTY", stata, out, {"status": "classified"},
                              fakes.Boom())
        self.assertEqual("no_datasets", result["status"])

    def test_a_run_without_a_classification_builds_no_plan(self):
        survey = fixtures.build(self.root)
        stata = fixtures.stata_dir(survey)
        out = self.root / "out"
        result = assembly.run("ASM", stata, out,
                              {"status": "model_call_failed"}, fakes.Boom())
        self.assertEqual("no_classification", result["status"])
        self.assertIn("no master", result["reason"])

    def test_a_survey_of_one_dataset_has_nothing_to_assemble(self):
        """CHANGED (2026-10-01, build P1, one-file survey). The test
        asserted the status no_plan, the reason "nothing to assemble" and
        no check run: Stata never ran a survey of one dataset, and no
        assembled.dta was saved. Then the harmonization run could never
        start on a one-file survey. The owner's go-ahead: "Yes! please
        prioritize that one... thats super important". The one dataset is
        now the whole plan: nothing to merge. Stata runs assembly.do as
        for any survey: the check run, a typed yes, the final run that
        saves assembled.dta. There is no keep question. The fake Stata
        reports the real rows and columns of roster.dta (counts only)."""
        import pyreadstat  # noqa: PLC0415

        # The fixture is built once on its own to read its counts.
        probe = fixtures.build_four_columns(self.root / "probe")
        raw = probe / "FOU_2026_LFS_V01_M" / "Data" / "Stata" / "roster.dta"
        _, meta = pyreadstat.read_dta(str(raw), metadataonly=True)
        rows, columns = meta.number_rows, meta.number_columns
        fake = stata_fakes.InProcessStata(
            self.root / "fake", {"master_rows": rows,
                                 "final": [rows, columns]})
        yes = Yes(True, True)
        typist = Typist()
        result, out, _ = assemble(
            self.root, fixtures.build_four_columns, "FOU_2026_LFS_V01_M",
            {"datasets": [
                {"file": "roster.dta", "relevant": True,
                 "relevance_reason": "A GLD variable can come from it.",
                 "classification": "all-in-one",
                 "concepts": ["age", "wage payment",
                              "household and person keys"],
                 "note": "The whole survey."}]},
            stata=fake, yes=yes, typist=typist)
        self.assertEqual("assembled", result["status"])
        self.assertEqual([], result["steps"])
        self.assertEqual("", result["reason"])
        self.assertEqual("roster.dta", result["master"])
        self.assertTrue(result["master_key"])
        # Two typed yes: the check run, then the final run that saves.
        self.assertEqual(2, len(yes.panels))
        self.assertIn("check run", yes.panels[0][0])
        self.assertIn("SAVE", yes.panels[1][0])
        self.assertTrue(any(assembly.ONE_DATASET in line
                            for line in yes.panels[0]))
        # No merge, so no keep question.
        self.assertEqual([], typist.prompts)
        # Two Stata runs: the check run saves nothing, the final run saves
        # in the durable assembly folder.
        self.assertEqual(2, len(fake.codes))
        self.assertIsNone(fake.saves[0])
        wanted = (stata_run.durable_save_dir(self.root / "FOU_2026_LFS")
                  / assembly.DATA_NAME)
        self.assertEqual(wanted, Path(fake.saves[1]))
        self.assertTrue(result["stata"]["check_run"]["ok"])
        self.assertEqual({"rows": rows, "columns": columns},
                         result["stata"]["final_run"]["final"])
        self.assertTrue(Path(result["saved"]).is_file())
        text = (out / assembly.DO_NAME).read_text()
        self.assertIn(stata_run.FINAL_SAVE, text)
        self.assertIn('use "`path_in_stata\'/roster.dta", clear', text)
        self.assertFalse([line for line in commands(text)
                          if line.startswith("merge ")])

    def test_a_failed_key_session_still_writes_the_plan_files(self):
        survey = fixtures.build(self.root)
        stata = fixtures.stata_dir(survey)
        out = self.root / "out"
        out.mkdir()
        records = dc.collect_facts(stata)
        classification = dc.classify(
            "ASM", records, out, FakeAdapter(fixtures.CLASSIFICATION_ANSWER))
        result = assembly.run("ASM", stata, out, classification, fakes.Boom(),
                              records=records, confirm=lambda lines: True)
        self.assertEqual("no_plan", result["status"])
        self.assertIn("no key was found for the master", result["reason"])
        self.assertTrue((out / assembly.JSON_NAME).is_file())
        self.assertTrue((out / assembly.MD_NAME).is_file())

    def test_the_review_reason_names_what_a_person_must_look_at(self):
        """CHANGED. The unmatched rows came from the pandas run; they come
        from Stata's counts now."""
        result, _, _ = assemble(self.root, fixtures.build,
                                fixtures.MASTER_FOLDER,
                                fixtures.CLASSIFICATION_ANSWER,
                                stata=FOUR_COUNTS, keeps=("1 3", "1 3"))
        self.assertIn("unmatched rows", result["review_reason"])

    def test_a_stale_sweep_takes_an_old_python_dataset_too(self):
        """CHANGED. The sweep removed the assembled.dta the pandas run
        saved in the metadata folder. Nothing writes it there now, and
        the sweep still removes one an older version left."""
        out = self.root / "out"
        out.mkdir()
        for name in assembly.OUTPUT_NAMES:
            (out / name).write_text("old")
        removed = assembly.remove_stale_outputs(out)
        self.assertEqual(sorted(assembly.OUTPUT_NAMES), sorted(removed))
        self.assertFalse((out / assembly.DATA_NAME).exists())


# ---------------------------------------------------------------------------
# a survey delivered as one dataset (build P1, 2026-10-01)
# ---------------------------------------------------------------------------
#
# NEW (2026-10-01, build P1). The owner's go-ahead: "Yes! please
# prioritize that one... thats super important". A survey with one
# relevant dataset gets a one-dataset plan: the master with its key and
# no step. Stata runs it as any plan and saves assembled.dta. The other
# stops stay as they were: no key for the master, no classification, no
# relevant dataset. A survey of two relevant datasets still merges.

ONE_FOLDER = "ONE_2026_LFS_V01_M"
EVERYTHING = {"file": "everything.dta", "relevant": True,
              "relevance_reason": "A GLD variable can come from it.",
              "classification": "all-in-one",
              "concepts": ["age", "wage payment", "household and person keys"],
              "note": "The whole survey."}
ONE_ANSWER = {"datasets": [EVERYTHING]}
# An invented X dataset: interviewer notes, one row per household.
NOTES_ANSWER = {"datasets": [EVERYTHING, {
    "file": "notes.dta", "relevant": False,
    "relevance_reason": "It holds interviewer notes. No GLD variable comes "
                        "from it.",
    "classification": "other", "concepts": ["interviewer remarks"],
    "note": "One row per household."}]}
# An invented U dataset: the education module of the same people.
EDUC_ANSWER = {"datasets": [EVERYTHING, {
    "file": "educ.dta", "relevant": True,
    "relevance_reason": "A GLD variable can come from it.",
    "classification": "educ",
    "concepts": ["years of education", "education level",
                 "household and person keys"],
    "note": "The education module, one row per person."}]}
NO_RELEVANT_ANSWER = {"datasets": [dict(
    EVERYTHING, relevant=False,
    relevance_reason="It holds no GLD variable in this invented case.")]}


def one_with_notes(root: Path) -> Path:
    """The one-file survey, and an X dataset of interviewer notes."""
    import pandas as pd  # noqa: PLC0415
    import pyreadstat  # noqa: PLC0415

    survey = one_fixtures.build_one_file(root)
    pyreadstat.write_dta(
        pd.DataFrame([{"hhid": hhid, "remark": f"r{hhid}"}
                      for hhid in range(1001, 1061)]),
        str(survey / ONE_FOLDER / "Data" / "Stata" / "notes.dta"),
        column_labels={"hhid": "Household id", "remark": "Interviewer remark"})
    return survey


def one_with_educ(root: Path) -> Path:
    """The one-file survey, and the education module as a second file."""
    import pyreadstat  # noqa: PLC0415

    survey = one_fixtures.build_one_file(root)
    pyreadstat.write_dta(
        one_fixtures.education(),
        str(survey / ONE_FOLDER / "Data" / "Stata" / "educ.dta"),
        column_labels=one_fixtures.EDU_LABELS,
        variable_value_labels=one_fixtures.EDU_VALUE_LABELS)
    return survey


def shape_of(path: Path) -> tuple[int, int, list[str]]:
    """(rows, columns, column names) of a .dta, from its metadata only."""
    import pyreadstat  # noqa: PLC0415

    _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
    return meta.number_rows, meta.number_columns, list(meta.column_names)


def prep_run(root: Path, builder, answer: dict, *, stata=None, yes=None,
             typist=None, runner_for=None, classified=True) -> dict:
    """Build, classify, find the keys, plan and run Stata, as the prep run
    does: the key session holds the relevant datasets only.

    ``stata`` is a fake, "real" or None. ``runner_for(session)`` builds
    the scripted agent (GreedySearch by default). ``classified`` False
    gives a classification that did not run."""
    survey = builder(root)
    stata_dir = survey / ONE_FOLDER / "Data" / "Stata"
    out = Path(root) / "out"
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata_dir)
    classification = (dc.classify(survey.name, records, out,
                                  FakeAdapter(answer)) if classified
                      else {"status": "model_call_failed"})
    reader = key_tools.DatasetReader(stata_dir)
    session = key_agent.KeySession(
        reader, dc.relevant_datasets(classification, reader.names()))
    runner = (runner_for or fakes.GreedySearch)(session)
    if stata == "real":
        stata = stata_run.GuardedStata(survey, STATA, stata_dir=stata_dir)
    yes = yes if yes is not None else Yes()
    typist = typist if typist is not None else Typist()
    ui = RecordingUI()
    with contextlib.redirect_stdout(io.StringIO()):
        result = assembly.run(survey.name, stata_dir, out, classification,
                              runner, records=records, confirm=yes,
                              ask=typist, stata=stata, reader=reader,
                              session=session, ui=ui)
    return {"survey": survey, "stata_dir": stata_dir, "out": out,
            "result": result, "session": session, "yes": yes,
            "typist": typist, "ui": ui}


class TestOneDataset(unittest.TestCase):
    """One relevant dataset and one X dataset, with the fake Stata. The
    fake reports the real rows and columns of everything.dta."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        probe = one_fixtures.build_one_file(root / "probe")
        cls.rows, cls.columns, _ = shape_of(
            probe / ONE_FOLDER / "Data" / "Stata" / "everything.dta")
        cls.fake = stata_fakes.InProcessStata(
            root / "fake", {"master_rows": cls.rows,
                            "final": [cls.rows, cls.columns]})
        cls.prep = prep_run(root / "survey", one_with_notes, NOTES_ANSWER,
                           stata=cls.fake, yes=Yes(True, True))
        cls.result = cls.prep["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_x_dataset_leaves_a_one_dataset_plan(self):
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        self.assertEqual("everything.dta", self.result["master"])
        self.assertTrue(self.result["master_key"])
        self.assertEqual([], self.result["steps"])
        self.assertEqual("", self.result["reason"])
        self.assertEqual(["notes.dta"], [gone["dataset"] for gone
                                         in self.result["not_relevant"]])
        self.assertTrue(assembly.one_dataset(self.result))

    def test_the_key_session_held_the_relevant_dataset_only(self):
        self.assertEqual(["everything.dta"], self.prep["session"].datasets)
        self.assertEqual(["everything.dta"],
                         [record["dataset"] for record
                          in self.result["keys"]])

    def test_two_typed_yes_and_no_keep_question(self):
        panels = self.prep["yes"].panels
        self.assertEqual(2, len(panels))
        self.assertIn("check run", panels[0][0])
        self.assertIn("SAVE", panels[1][0])
        self.assertEqual([], self.prep["typist"].prompts)

    def test_stata_never_opens_the_x_dataset(self):
        self.assertEqual(2, len(self.fake.codes))
        for code in self.fake.codes:
            self.assertFalse([line for line in commands(code)
                              if "notes.dta" in line])
        self.assertIsNone(self.fake.saves[0])
        self.assertEqual(
            stata_run.durable_save_dir(self.prep["survey"])
            / assembly.DATA_NAME, Path(self.fake.saves[1]))
        self.assertTrue(Path(self.result["saved"]).is_file())

    def test_the_do_file_names_the_x_dataset_and_saves(self):
        text = (self.prep["out"] / assembly.DO_NAME).read_text()
        self.assertIn("* notes.dta: not relevant to GLD (X): ", text)
        self.assertIn("* " + assembly.one_dataset_sentence(self.result),
                      text)
        self.assertIn('use "`path_in_stata\'/everything.dta", clear', text)
        self.assertIn(stata_run.FINAL_SAVE, text)
        self.assertFalse([line for line in commands(text)
                          if line.startswith(("merge ", "append "))])
        # The save comes after the one-dataset line and the GLD_FINAL line.
        self.assertLess(text.index(assembly.ONE_DATASET),
                        text.index('display "GLD_FINAL'))
        self.assertLess(text.index('display "GLD_FINAL'),
                        text.index(stata_run.FINAL_SAVE))

    def test_the_screen_and_the_report_say_it_in_plain_words(self):
        sentence = assembly.one_dataset_sentence(self.result)
        self.assertEqual("One dataset: nothing to merge. The assembled "
                         "dataset is everything.dta.", sentence)
        screen = RecordingUI()
        assembly.render(self.result, screen)
        self.assertIn(f"   {sentence}", screen.lines)
        self.assertFalse(any("no plan" in line for line in screen.lines))
        self.assertEqual(1, len(screen.tables))
        master_row = screen.tables[0][1][0]
        self.assertEqual("master", master_row[1])
        self.assertEqual(str(self.rows), master_row[7])
        markdown = (self.prep["out"] / assembly.MD_NAME).read_text()
        self.assertIn(sentence, markdown)
        self.assertNotIn("No plan was built", markdown)
        self.assertIn("- Status: `assembled`", markdown)

    def test_the_panels_name_no_merge_and_no_keep_question(self):
        check, final = self.prep["yes"].panels
        self.assertIn(f"  {assembly.one_dataset_sentence(self.result)}",
                      check)
        self.assertIn("  This run saves no dataset. There is no merge, so "
                      "there is no keep question.", check)
        self.assertIn("  The log gives the rows and the columns of the "
                      "dataset. No data value is read.", check)
        for panel in (check, final):
            self.assertFalse([line for line in panel if "_merge" in line])
        self.assertTrue(any(line.startswith("  Stata saves the assembled "
                                            "dataset to ")
                            for line in final))

    def test_the_review_reason_is_empty(self):
        self.assertEqual("", self.result["review_reason"])


class TestTheOtherStopsStay(unittest.TestCase):
    """The cases the one-dataset plan must not change, with the fake
    Stata and a typed yes ready for every panel."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.fake = stata_fakes.InProcessStata(self.root / "fake",
                                               FOUR_COUNTS)

    def test_a_one_file_master_with_no_key_still_builds_no_plan(self):
        run = prep_run(self.root, one_fixtures.build_one_file, ONE_ANSWER,
                       stata=self.fake, runner_for=lambda s: fakes.Boom())
        result = run["result"]
        self.assertEqual("no_plan", result["status"])
        self.assertIn("no key was found for the master", result["reason"])
        self.assertFalse(assembly.one_dataset(result))
        self.assertEqual([], run["yes"].panels)
        self.assertEqual([], self.fake.codes)
        text = (run["out"] / assembly.DO_NAME).read_text()
        self.assertIn("nothing to assemble and nothing to save", text)
        self.assertNotIn(stata_run.FINAL_SAVE, text)
        self.assertNotIn(assembly.ONE_DATASET, text)
        screen = RecordingUI()
        assembly.render(result, screen)
        self.assertTrue(any("no plan:" in line for line in screen.lines))
        self.assertFalse(any(assembly.ONE_DATASET in line
                             for line in screen.lines))

    def test_a_classification_that_did_not_run_still_stops(self):
        run = prep_run(self.root, one_fixtures.build_one_file, ONE_ANSWER,
                       stata=self.fake, classified=False)
        self.assertEqual("no_classification", run["result"]["status"])
        self.assertEqual([], run["yes"].panels)
        self.assertEqual([], self.fake.codes)

    def test_a_survey_with_no_relevant_dataset_still_stops(self):
        run = prep_run(self.root, one_fixtures.build_one_file,
                       NO_RELEVANT_ANSWER, stata=self.fake)
        result = run["result"]
        self.assertEqual("no_plan", result["status"])
        self.assertEqual(dc.NO_RELEVANT_SENTENCE, result["reason"])
        self.assertFalse(assembly.one_dataset(result))
        self.assertEqual([], run["yes"].panels)
        self.assertEqual([], self.fake.codes)
        self.assertNotIn(stata_run.FINAL_SAVE,
                         (run["out"] / assembly.DO_NAME).read_text())

    def test_a_two_file_survey_still_merges(self):
        typist = Typist("1 3")
        run = prep_run(self.root, one_with_educ, EDUC_ANSWER,
                       stata=self.fake, typist=typist)
        result = run["result"]
        self.assertEqual("assembled", result["status"], result.get("errors"))
        self.assertEqual("everything.dta", result["master"])
        self.assertEqual([("merge", "educ.dta")],
                         [(step["operation"], step["input"])
                          for step in result["steps"]])
        self.assertEqual(1, len(typist.prompts))
        self.assertFalse(assembly.one_dataset(result))
        texts = [(run["out"] / assembly.DO_NAME).read_text(),
                 (run["out"] / assembly.MD_NAME).read_text(),
                 json.dumps(result, default=str),
                 *("\n".join(panel) for panel in run["yes"].panels)]
        for text in texts:
            self.assertNotIn(assembly.ONE_DATASET, text)
        self.assertTrue(any("_merge == 1" in line
                            for line in run["yes"].panels[0]))


class TestThePrepChatRunsOneDataset(unittest.TestCase):
    """The prep chat's run_assembly_do on a one-dataset plan. The fake
    Stata runs as its own process behind the real guard."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def chat(self, runner_for=None):
        import prep_tools  # noqa: PLC0415

        run = prep_run(self.root / "survey", one_fixtures.build_one_file,
                       ONE_ANSWER, runner_for=runner_for)
        exe = str(stata_fakes.fake_exe(self.root / "fake",
                                       {"master_rows": 150,
                                        "final": [150, 16]}))
        chat = prep_tools.PrepTools(run["survey"], metadata_dir=run["out"])
        return run, chat, mock.patch.object(prep_tools.PrepTools,
                                            "_stata_exe", return_value=exe)

    def test_a_one_dataset_plan_reaches_the_typed_yes(self):
        run, chat, exe = self.chat()
        self.assertEqual("planned", run["result"]["status"])
        no = Typist("no")
        with exe, contextlib.redirect_stdout(io.StringIO()):
            answer = chat.run_assembly_do(confirm=no)
        self.assertIn("did not confirm", answer)
        self.assertEqual(1, len(no.prompts))
        self.assertFalse((stata_run.durable_save_dir(run["survey"])
                          / assembly.DATA_NAME).exists())

    def test_a_yes_saves_the_one_dataset(self):
        run, chat, exe = self.chat()
        with exe, contextlib.redirect_stdout(io.StringIO()):
            answer = chat.run_assembly_do(confirm=Typist("yes"))
        self.assertIn("(final run)", answer)
        self.assertIn("master everything.dta: 150 row(s)", answer)
        report = json.loads((run["out"] / assembly.JSON_NAME).read_text())
        self.assertEqual("assembled", report["status"])
        self.assertEqual("saved", report["stata"]["status"])
        self.assertTrue((stata_run.durable_save_dir(run["survey"])
                         / assembly.DATA_NAME).is_file())

    def test_a_master_with_no_key_still_has_nothing_to_run(self):
        run, chat, exe = self.chat(runner_for=lambda s: fakes.Boom())
        self.assertEqual("no_plan", run["result"]["status"])
        no = Typist("yes")
        with exe, contextlib.redirect_stdout(io.StringIO()):
            answer = chat.run_assembly_do(confirm=no)
        self.assertIn("the plan holds no step", answer)
        self.assertEqual([], no.prompts)


@needs_stata
class TestOneDatasetInStata(unittest.TestCase):
    """Real Stata saves the one dataset as assembled.dta, with the same
    rows and the same columns in the same order. Counts and names only."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.prep = prep_run(Path(cls._tmp.name), one_fixtures.build_one_file,
                           ONE_ANSWER, stata="real", yes=Yes(True, True))
        cls.result = cls.prep["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_stata_saves_the_dataset_in_the_durable_folder(self):
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        self.assertEqual("saved", self.result["stata"]["status"])
        wanted = (stata_run.durable_save_dir(self.prep["survey"])
                  / assembly.DATA_NAME)
        self.assertEqual(wanted.resolve(),
                         Path(self.result["saved"]).resolve())
        self.assertTrue(wanted.is_file())

    def test_the_saved_dataset_has_the_rows_and_columns_of_the_file(self):
        raw = shape_of(self.prep["stata_dir"] / "everything.dta")
        saved = shape_of(Path(self.result["saved"]))
        self.assertEqual(raw, saved)
        rows, columns, _ = raw
        self.assertEqual({"rows": rows, "columns": columns},
                         self.result["stata"]["final_run"]["final"])
        self.assertEqual(rows, self.result["stata"]["check_run"]
                         ["master_rows"])

    def test_the_check_run_saved_nothing(self):
        check = self.result["stata"]["check_run"]
        self.assertTrue(check["ok"])
        self.assertFalse(check["saves"])
        self.assertEqual("", check["saved"])


if __name__ == "__main__":
    unittest.main()
