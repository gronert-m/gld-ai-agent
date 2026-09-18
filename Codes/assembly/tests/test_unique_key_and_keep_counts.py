"""The two faults the checker found on 2026-09-18, and their fixes.

1. A key that is not unique stops a 1:1 or m:1 merge in Stata with
   r(459). Batch Stata wraps the message at 79 characters, so the word
   "data" went to the next line and the parser missed the side. The
   screen then gave Stata's raw message instead of "the key is not
   unique in <file>, so the merge is not appropriate". The parser now
   joins the message block, the guard sets the line size to 255, and an
   r(459) at a merge gives the sentence even when the side cannot be
   read.

2. The check run keeps every row. A keep rule that drops rows changes
   what reaches the later merges, so the counts the person saw for those
   merges were not the counts of the final run. Stata now counts again
   before it asks about such a merge. Each rule keeps the counts it was
   typed from, and a run whose counts differ gives a note and a review
   reason. The prep chat runs a check run, and saves nothing, while a
   rule waits for its counts. When a person declines the count again,
   the old counts of the later merges stay in the table with a note that
   they no longer hold.

The fake Stata writes the log real Stata writes. The real-Stata classes
are skipped on a machine without Stata. No model and no network.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness",
                CODES / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import prep_tools  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402

STATA = stata_exec.find_stata_exe()
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")

# Excerpts of two logs that real Stata 19 (StataMP) wrote on 2026-09-18
# for the four-dataset survey, with one row of persons_feb.dta (master
# side) or of educ.dta (using side) written twice. Stata wrapped the
# message at 79 characters: "data" is alone on the next line.
MASTER_LOG = """\
. display "GLD_STEP 3 BEGIN"
GLD_STEP 3 BEGIN

. merge 1:1 hhid pid month using "`raw'/educ.dta"
variables hhid pid month do not uniquely identify observations in the master
    data
r(459);

end of do-file
r(459);
"""
USING_LOG = MASTER_LOG.replace("in the master", "in the using")

# The counts real Stata writes for the four-dataset survey. The first
# check run keeps every row. After the keep rule 3 at step 2, the 50
# persons without a household are gone, and their 50 education rows
# become _merge == 2 at step 3.
FIRST_RUN = {"1": {"APPEND": 150, "ROWS": 300},
             "2": {"MERGE1": 50, "MERGE2": 0, "MERGE3": 250, "ROWS": 300,
                   "KEPT": 300},
             "3": {"MERGE1": 0, "MERGE2": 0, "MERGE3": 300, "ROWS": 300,
                   "KEPT": 300}}
AFTER_RULE_3 = {"1": {"APPEND": 150, "ROWS": 300},
                "2": {"MERGE1": 50, "MERGE2": 0, "MERGE3": 250, "ROWS": 300,
                      "KEPT": 250},
                "3": {"MERGE1": 0, "MERGE2": 50, "MERGE3": 250, "ROWS": 300,
                      "KEPT": 300}}
RECOUNT_SCRIPT = {"master_rows": 150, "final": [300, 17],
                  "runs": [{"counts": FIRST_RUN},
                           {"counts": AFTER_RULE_3}]}

WANTED_USING = ("Stata stopped at step 3 (merge educ.dta) with r(459): the "
                "key is not unique in educ.dta, so the merge is not "
                "appropriate.")
WANTED_MASTER = ("Stata stopped at step 3 (merge educ.dta) with r(459): the "
                 "key is not unique in the master, persons_jan.dta as the "
                 "steps before step 3 leave it, so the merge is not "
                 "appropriate.")


class FakeOutcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    def __init__(self, answer):
        self.answer = answer

    def classify(self, packet):
        return FakeOutcome(json.loads(json.dumps(self.answer)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class Quiet:
    """Stands in for Codes/readiness/ui.py and keeps the table titles."""

    def __init__(self):
        self.titles: list[str] = []

    def flat_table(self, *args, **kwargs):
        pass

    def footnotes(self, *args, **kwargs):
        pass

    def styled(self, text, *args, **kwargs):
        self.titles.append(str(text))


class Person:
    """A fake person: the typed yes answers and the typed keep rules."""

    def __init__(self, yes=(), keeps=()):
        self.yes = list(yes)
        self.keeps = list(keeps)
        self.panels: list[list[str]] = []
        self.prompts: list[str] = []

    def confirm(self, lines) -> bool:
        self.panels.append(list(lines))
        return self.yes.pop(0) if self.yes else True

    def ask(self, prompt: str = "") -> str:
        self.prompts.append(str(prompt))
        return self.keeps.pop(0) if self.keeps else ""


def four_plan() -> dict:
    """The plan of the four-dataset survey, as build_plan gives it."""
    return {"master": "persons_jan.dta",
            "steps": [{"n": 1, "operation": "append",
                       "input": "persons_feb.dta"},
                      {"n": 2, "operation": "merge", "input": "hh.dta",
                       "key": ["hhid"], "expected": "m:1"},
                      {"n": 3, "operation": "merge", "input": "educ.dta",
                       "key": ["hhid", "pid", "month"], "expected": "1:1"}]}


def write_twice(path: Path) -> None:
    """Write the first row of one raw file a second time.

    The test builds its own survey, so this writes a raw fixture file,
    as the fixture builder does. It runs before Stata, never during it.
    """
    frame, meta = pyreadstat.read_dta(str(path))
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    pyreadstat.write_dta(frame, str(path),
                         column_labels=dict(zip(meta.column_names,
                                                meta.column_labels)))


def run_four(root: Path, person: Person, stata, *, before_stata=None):
    """The assembly step on the four-dataset survey. Returns a dict.

    ``before_stata(survey)`` runs once, after the plan is written and
    before Stata runs: the checker changed a raw file at that moment.
    """
    survey = fixtures.build(root)
    stata_dir = fixtures.stata_dir(survey)
    out = root / "Y" / "metadata"
    out.mkdir(parents=True)
    records = dc.collect_facts(stata_dir)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(fixtures.CLASSIFICATION_ANSWER))
    reader = key_tools.DatasetReader(stata_dir)
    session = key_agent.KeySession(reader, reader.names())
    if stata == "real":
        stata = stata_run.GuardedStata(survey, STATA, stata_dir=stata_dir)
    changed = []

    def confirm(lines):
        if before_stata and not changed:
            changed.append(True)
            before_stata(survey)
        return person.confirm(lines)

    ui = Quiet()
    with contextlib.redirect_stdout(io.StringIO()) as shown:
        result = assembly.run(
            survey.name, stata_dir, out, classification,
            fakes.GreedySearch(session), records=records, confirm=confirm,
            ask=person.ask, stata=stata, reader=reader, session=session,
            survey_root=survey, ui=ui)
    return {"survey": survey, "out": out, "result": result,
            "shown": shown.getvalue(), "ui": ui,
            "durable": stata_run.durable_save_dir(survey)
            / assembly.DATA_NAME}


def step_note(result: dict, name: str) -> str:
    row = next(row for row in result["rows"] if row["input"] == name)
    return result["notes"][row["note"] - 1] if row["note"] else ""


# ---------------------------------------------------------------------------
# 1. the r(459) sentence
# ---------------------------------------------------------------------------


class TestTheR459MessageOnTwoLines(unittest.TestCase):
    """The message as real Stata wraps it, read from a log."""

    def test_the_master_side_is_read_from_two_lines(self):
        parsed = stata_run.parse_log(MASTER_LOG)
        self.assertEqual({"columns": ["hhid", "pid", "month"],
                          "side": "master"}, parsed["not_unique"])
        self.assertEqual(3, parsed["last_step"])

    def test_the_using_side_is_read_from_two_lines(self):
        parsed = stata_run.parse_log(USING_LOG)
        self.assertEqual({"columns": ["hhid", "pid", "month"],
                          "side": "using"}, parsed["not_unique"])

    def test_the_one_line_form_is_still_read(self):
        """The other direction: a message Stata did not wrap."""
        log = ("GLD_STEP 2 BEGIN\n. merge m:1 hhid using x\n"
               "variable hhid does not uniquely identify observations in "
               "the using data\nr(459);\n")
        self.assertEqual({"columns": ["hhid"], "side": "using"},
                         stata_run.parse_log(log)["not_unique"])

    def test_another_code_is_not_read_as_a_key_that_is_not_unique(self):
        log = ("GLD_STEP 3 BEGIN\n. merge 1:1 hhid using x\n"
               "variable hhid not found\n    in the using data\nr(111);\n")
        self.assertIsNone(stata_run.parse_log(log)["not_unique"])

    def test_the_two_line_message_gives_the_sentence_on_either_side(self):
        for log, wanted in ((USING_LOG, WANTED_USING),
                            (MASTER_LOG, WANTED_MASTER)):
            outcome = dict(stata_run.parse_log(log), ok=False)
            said = assembly.failure_sentence(four_plan(), outcome)
            self.assertIn(wanted, said)
            self.assertIn("Stata named the key hhid pid month.", said)

    def test_an_r459_whose_side_cannot_be_read_still_gives_the_sentence(self):
        outcome = {"ok": False, "r_codes": [459], "last_step": 3,
                   "not_unique": None,
                   "error_lines": ["something Stata said", "r(459);"]}
        said = assembly.failure_sentence(four_plan(), outcome)
        self.assertIn("Stata stopped at step 3 (merge educ.dta) with r(459): "
                      "the key is not unique in", said)
        self.assertIn("so the merge is not appropriate.", said)
        self.assertIn("the log does not say which side", said)
        self.assertIn("The key of the step is hhid pid month.", said)

    def test_the_pipeline_gives_the_sentence_for_a_wrapped_message(self):
        """The fake writes the message on two lines, as Stata does."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = {"master_rows": 150, "counts": FIRST_RUN,
                      "fail_at": 3, "fail_code": 459,
                      "fail_message": MASTER_LOG.splitlines()[4] + "\n"
                                      "    data"}
            fake = stata_fakes.InProcessStata(root / "fake", script)
            person = Person()
            built = run_four(root, person, fake)
            result = built["result"]
            self.assertIn("\n    data\nr(459);",
                          (root / "fake" / "run_1.log").read_text())
            self.assertEqual("stata_failed", result["status"])
            self.assertIn(WANTED_MASTER, result["errors"][-1])
            self.assertIn(WANTED_MASTER, step_note(result, "educ.dta"))
            self.assertEqual([], person.prompts, "a failed run asked for a "
                                                 "keep rule")
            self.assertEqual("", result["saved"])

    def test_the_guard_sets_the_widest_line_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = fixtures.build(Path(tmp))
            exe = stata_fakes.fake_exe(Path(tmp) / "fake", {})
            ran = stata_exec.run_guarded(survey, 'display "x"\n', str(exe))
            staged = Path(ran["staged_do"]).read_text()
        self.assertIn("\nset linesize 255\n", staged)
        self.assertLess(staged.index("set linesize 255"),
                        staged.index('display "x"'))


@needs_stata
class TestTheR459InRealStata(unittest.TestCase):
    """Real Stata, a three-column key, a row written twice after the plan.

    The checker's two cases: one row of educ.dta twice (the using side)
    and one row of persons_feb.dta twice (the master, after the append).
    """

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.runs = {}
        for side, name in (("using", "educ.dta"),
                           ("master", "persons_feb.dta")):
            person = Person()
            cls.runs[side] = run_four(
                root / side, person, "real",
                before_stata=lambda survey, name=name: write_twice(
                    fixtures.stata_dir(survey) / name))
            cls.runs[side]["person"] = person

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_using_side_gives_the_sentence(self):
        result = self.runs["using"]["result"]
        self.assertEqual("stata_failed", result["status"])
        self.assertIn(WANTED_USING, result["errors"][-1])
        self.assertEqual("using",
                         result["stata"]["check_run"]["not_unique"]["side"])

    def test_the_master_side_gives_the_sentence(self):
        result = self.runs["master"]["result"]
        self.assertEqual("stata_failed", result["status"])
        self.assertIn(WANTED_MASTER, result["errors"][-1])
        self.assertIn(WANTED_MASTER, step_note(result, "educ.dta"))

    def test_nothing_is_saved_and_no_keep_rule_is_asked(self):
        for side, built in self.runs.items():
            self.assertEqual("", built["result"]["saved"], side)
            self.assertFalse(built["durable"].exists(), side)
            self.assertEqual([], built["person"].prompts, side)
            self.assertEqual(1, len(built["person"].panels), side)


# ---------------------------------------------------------------------------
# 2. the counts a keep rule is typed from
# ---------------------------------------------------------------------------


class TestWhenTheCountsOfARunHold(unittest.TestCase):
    """counts_hold, both directions. A rule that drops only an empty group
    keeps the counts, so correct work is not sent back to Stata."""

    def outcome(self, keeps=None):
        plan = four_plan()
        record = {"steps": [{"n": int(n), "added": 150, "rows": 300}
                            if n == "1" else
                            {"n": int(n), "merge1": c["MERGE1"],
                             "merge2": c["MERGE2"], "merge3": c["MERGE3"],
                             "rows": c["ROWS"], "kept": c["KEPT"]}
                            for n, c in FIRST_RUN.items()],
                  "keeps": keeps or {},
                  "shape_fingerprint": assembly.plan_fingerprint(
                      plan, keep=False)}
        return plan, record

    def test_the_first_merge_always_holds(self):
        plan, run = self.outcome()
        plan["steps"][1]["keep"] = [3]
        self.assertTrue(assembly.counts_hold(plan, run, 2))

    def test_a_rule_that_drops_rows_breaks_the_later_counts(self):
        plan, run = self.outcome()
        plan["steps"][1]["keep"] = [3]
        self.assertFalse(assembly.counts_hold(plan, run, 3))
        self.assertEqual([(2, (3,), 50)],
                         assembly.rules_that_drop(plan, run, 3))

    def test_a_rule_that_drops_an_empty_group_keeps_the_later_counts(self):
        plan, run = self.outcome()
        plan["steps"][1]["keep"] = [1, 3]
        self.assertTrue(assembly.counts_hold(plan, run, 3))

    def test_a_run_of_the_same_rules_holds(self):
        plan, run = self.outcome(keeps={"2": [3]})
        plan["steps"][1]["keep"] = [3]
        self.assertTrue(assembly.counts_hold(plan, run, 3))

    def test_a_run_of_another_plan_shape_never_holds(self):
        plan, run = self.outcome()
        run["shape_fingerprint"] = "another plan"
        self.assertFalse(assembly.counts_hold(plan, run, 2))

    def test_the_stale_note_comes_only_when_the_counts_do_not_hold(self):
        """Both directions: the note names the rule that drops rows, and a
        step whose counts hold gets no note."""
        plan, run = self.outcome()
        plan["steps"][1]["keep"] = [3]
        said = assembly.stale_sentence(plan, plan["steps"][2], run)
        self.assertIn("Stata counted this step with other keep rules before "
                      "it. Now the keep rule 3 of step 2 drops 50 row(s). "
                      "These counts therefore no longer hold.", said)
        self.assertEqual("", assembly.stale_sentence(plan, plan["steps"][1],
                                                     run))
        plan["steps"][1]["keep"] = [1, 3]
        self.assertEqual("", assembly.stale_sentence(plan, plan["steps"][2],
                                                     run))


class TestTheQuestionShowsTheCountsTheFinalRunUses(unittest.TestCase):
    """The pipeline with the fake Stata, which counts step 3 differently
    after the keep rule 3 at step 2, as real Stata does."""

    def run_it(self, yes=(), keeps=("3", "1 2 3"), script=None):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.fake = stata_fakes.InProcessStata(root / "fake",
                                               script or RECOUNT_SCRIPT)
        self.person = Person(yes=yes, keeps=keeps)
        return run_four(root, self.person, self.fake)

    def test_stata_counts_again_before_the_later_question(self):
        built = self.run_it()
        result = built["result"]
        self.assertEqual(3, len(self.fake.codes))
        self.assertEqual([None, None], self.fake.saves[:2])
        self.assertIn("keep if inlist(_merge, 3)", self.fake.codes[1])
        self.assertNotIn("keep if inlist(_merge, 1, 2, 3)",
                         self.fake.codes[1])
        panels = self.person.panels
        self.assertEqual(3, len(panels))
        self.assertIn("again, as a check run", panels[1][0])
        self.assertIn("Before step 3, the keep rule 3 of step 2 drops 50 "
                      "row(s) that the last run still held.",
                      "\n".join(panels[1]))
        self.assertIn("SAVE", panels[2][0])
        self.assertEqual("assembled", result["status"])
        self.assertEqual(2, result["stata"]["check_runs"])

    def test_the_question_of_step_3_shows_the_new_counts(self):
        built = self.run_it()
        shown = built["shown"]
        at = shown.index("Step 3. merge educ.dta")
        question = shown[at:]
        self.assertIn("_merge == 2:  50", question)
        self.assertIn("_merge == 3: 250", question)
        self.assertNotIn("_merge == 3: 300", question)

    def test_the_rule_keeps_the_counts_it_was_typed_from(self):
        result = self.run_it()["result"]
        educ = result["steps"][2]
        self.assertEqual({"merge1": 0, "merge2": 50, "merge3": 250},
                         educ["keep_counts"])
        self.assertEqual({"merge1": 0, "merge2": 0, "merge3": 300},
                         educ["first_check_counts"])
        self.assertEqual({"merge1": 50, "merge2": 0, "merge3": 250},
                         result["steps"][1]["keep_counts"])
        self.assertNotIn("first_check_counts", result["steps"][1])
        self.assertEqual({}, assembly.keep_problems(
            assembly._plan_view(result), result["stata"]["final_run"]))
        self.assertNotIn("changed after the keep rule",
                         result["review_reason"])

    def test_the_note_and_the_reports_hold_both_counts(self):
        built = self.run_it()
        result = built["result"]
        note = step_note(result, "educ.dta")
        self.assertIn("Stata counted this step again, because the keep "
                      "rule 3 of step 2 drops 50 row(s) before it.", note)
        self.assertIn("The first check run counted 0, 0 and 300 row(s)",
                      note)
        self.assertIn("The keep rule 1 2 3 was typed from the new count: "
                      "0, 50 and 250.", note)
        markdown = (built["out"] / assembly.MD_NAME).read_text()
        self.assertIn("## Keep rules", markdown)
        self.assertIn("| 3 | `educ.dta` | 1 2 3 | 0 / 50 / 250 | 0 / 0 / 300 "
                      "| 0 / 50 / 250 | 300 |", markdown)
        blob = json.loads((built["out"] / assembly.JSON_NAME).read_text())
        self.assertEqual(educ_counts(blob, "keep_counts"),
                         {"merge1": 0, "merge2": 50, "merge3": 250})
        self.assertEqual(educ_counts(blob, "first_check_counts"),
                         {"merge1": 0, "merge2": 0, "merge3": 300})

    def test_a_declined_recount_saves_nothing_and_asks_nothing_more(self):
        """The checker's answers: yes, 3, then "1 2 3" at the question
        that is now the recount's typed yes. That is not a yes."""
        built = self.run_it(yes=(True, False))
        result = built["result"]
        self.assertEqual("keep_not_chosen", result["status"])
        self.assertTrue(result["stata"]["recount_declined"])
        self.assertEqual(3, result["stata"]["stopped_at_step"])
        self.assertEqual(1, len(self.fake.codes))
        self.assertEqual(1, len(self.person.prompts))
        self.assertIsNone(result["stata"]["final_run"])
        self.assertEqual("", result["saved"])
        self.assertFalse(built["durable"].exists())
        text = (built["out"] / assembly.DO_NAME).read_text()
        self.assertIn("keep if inlist(_merge, 3)", text)
        self.assertIn("No keep rule is chosen for step 3", text)

    def test_a_declined_recount_marks_the_old_counts_of_step_3(self):
        """The table still shows the counts of the first check run for
        step 3. The note says that they no longer hold."""
        built = self.run_it(yes=(True, False))
        result = built["result"]
        self.assertIn("Stata counted this step with other keep rules before "
                      "it. Now the keep rule 3 of step 2 drops 50 row(s). "
                      "These counts therefore no longer hold.",
                      step_note(result, "educ.dta"))
        self.assertNotIn("no longer hold", step_note(result, "hh.dta"))
        self.assertIn("no longer hold",
                      (built["out"] / assembly.MD_NAME).read_text())

    def test_counts_that_hold_get_no_stale_note(self):
        """The other direction: after the count again and the final run,
        no note says that the counts no longer hold."""
        result = self.run_it()["result"]
        self.assertEqual("assembled", result["status"])
        self.assertFalse(any("no longer hold" in note
                             for note in result["notes"]), result["notes"])

    def test_a_rule_that_drops_nothing_needs_no_recount(self):
        """The other direction: 1 3 at step 2 drops no row, because
        _merge == 2 is empty there. Two runs and two yes answers."""
        built = self.run_it(keeps=("1 3", "1 2 3"))
        self.assertEqual(2, len(self.fake.codes))
        self.assertEqual(2, len(self.person.panels))
        self.assertEqual("assembled", built["result"]["status"])
        self.assertEqual(1, built["result"]["stata"]["check_runs"])
        self.assertNotIn("first_check_counts",
                         built["result"]["steps"][2])

    def test_a_final_run_that_counts_otherwise_gets_a_note(self):
        """The data changed between the check run and the final run: the
        fake counts step 3 differently in the second run. The rule 1 3
        at step 2 drops no row, so no recount runs."""
        script = {"master_rows": 150, "final": [300, 17],
                  "runs": [{"counts": FIRST_RUN},
                           {"counts": dict(AFTER_RULE_3, **{"2": FIRST_RUN[
                               "2"]})}]}
        built = self.run_it(keeps=("1 3", "1 2 3"), script=script)
        result = built["result"]
        note = step_note(result, "educ.dta")
        self.assertIn("The keep rule 1 2 3 of step 3 was typed from 0, 0 "
                      "and 300 row(s) with _merge == 1, 2 and 3. This run "
                      "counted 0, 50 and 250. The rows that reach this step "
                      "changed after the rule was typed.", note)
        self.assertIn("With keep 1 2 3, 300 row(s) stay.", note)
        self.assertIn("1 merge(s) whose counts changed after the keep rule "
                      "was typed", result["review_reason"])
        markdown = (built["out"] / assembly.MD_NAME).read_text()
        self.assertIn("| 3 | `educ.dta` | 1 2 3 | 0 / 0 / 300 |  "
                      "| 0 / 50 / 250 | 300 |", markdown)


def educ_counts(blob: dict, name: str) -> dict:
    step = next(step for step in blob["steps"]
                if step["input"] == "educ.dta")
    return step.get(name)


@needs_stata
class TestTheRecountInRealStata(unittest.TestCase):
    """The checker's case in real Stata: keep 3 at step 2, then 1 2 3 at
    step 3. The question of step 3 shows 0, 50 and 250, the final run
    counts the same, and the 50 education rows it keeps are counted."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.person = Person(keeps=("3", "1 2 3"))
        cls.built = run_four(Path(cls._tmp.name), cls.person, "real")
        cls.result = cls.built["result"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_three_runs_and_the_save(self):
        self.assertEqual(3, len(self.person.panels))
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual(self.built["durable"], Path(self.result["saved"]))
        self.assertEqual({"rows": 300, "columns": 17},
                         self.result["stata"]["final_run"]["final"])

    def test_the_question_counts_are_the_final_counts(self):
        final = assembly.run_counts(self.result["stata"]["final_run"], 3)
        educ = self.result["steps"][2]
        self.assertEqual({"merge1": 0, "merge2": 50, "merge3": 250},
                         educ["keep_counts"])
        self.assertEqual(educ["keep_counts"], assembly.merge_counts(final))
        self.assertEqual({"merge1": 0, "merge2": 0, "merge3": 300},
                         educ["first_check_counts"])
        self.assertIn("_merge == 2:  50", self.built["shown"][
            self.built["shown"].index("Step 3. merge educ.dta"):])

    def test_the_note_names_the_recount(self):
        self.assertIn("Stata counted this step again, because the keep "
                      "rule 3 of step 2 drops 50 row(s) before it.",
                      step_note(self.result, "educ.dta"))


class TestThePrepChatWaitsForTheCounts(unittest.TestCase):
    """The prep chat sets rules one by one, so a rule can be typed from
    counts an earlier rule changes. run_assembly_do then runs a check
    run with every rule applied, saves nothing, and names the step.
    Real Stata when it is installed, the fake with two counts otherwise."""

    @classmethod
    def setUpClass(cls):
        from test_prep_chat import Keyboard, assemble  # noqa: PLC0415

        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        built = assemble(root)
        cls.survey = built["survey"]
        cls.out = built["out"]
        chat = prep_tools.PrepTools(cls.survey, metadata_dir=cls.out)
        script = {"master_rows": 150, "final": [300, 17],
                  "runs": [{"counts": FIRST_RUN},
                           {"counts": AFTER_RULE_3}]}
        exe = STATA or str(stata_fakes.fake_exe(root / "fake", script))
        cls.durable = (stata_run.durable_save_dir(cls.survey)
                       / assembly.DATA_NAME)
        cls.said = {}
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=exe):
            for name, call in (
                    ("check", lambda: chat.run_assembly_do(
                        confirm=Keyboard("yes"))),
                    ("keep2", lambda: chat.set_merge_keep(
                        2, "3", confirm=Keyboard("yes"))),
                    ("keep3", lambda: chat.set_merge_keep(
                        3, "1 2 3", confirm=Keyboard("yes"))),
                    ("waiting", lambda: chat.run_assembly_do(
                        confirm=Keyboard("yes")))):
                with contextlib.redirect_stdout(io.StringIO()) as shown:
                    cls.said[name] = call()
                cls.said[name + " screen"] = shown.getvalue()
            cls.saved_while_waiting = cls.durable.exists()
            for name, call in (
                    ("keep3 again", lambda: chat.set_merge_keep(
                        3, "1 2 3", confirm=Keyboard("yes"))),
                    ("final", lambda: chat.run_assembly_do(
                        confirm=Keyboard("yes")))):
                with contextlib.redirect_stdout(io.StringIO()) as shown:
                    cls.said[name] = call()
                cls.said[name + " screen"] = shown.getvalue()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_panel_warns_that_the_counts_may_not_hold(self):
        screen = self.said["keep3 screen"]
        self.assertIn("_merge == 3: 300", screen)
        self.assertIn("These counts may no longer hold", screen)
        self.assertIn("That run had other keep rules before this step: "
                      "now the keep rule 3 of step 2 drops 50 row(s).",
                      screen)
        self.assertIn("run_assembly_do runs a check run", self.said["keep3"])

    def test_the_waiting_run_is_a_check_run_that_names_the_step(self):
        screen = self.said["waiting screen"]
        self.assertIn("as a check run", screen)
        self.assertNotIn("SAVE the assembled dataset", screen)
        answer = self.said["waiting"]
        self.assertIn("(check run)", answer)
        self.assertIn("CHANGED: The keep rule 1 2 3 of step 3 was typed from "
                      "0, 0 and 300 row(s) with _merge == 1, 2 and 3. This "
                      "run counted 0, 50 and 250. Before this step, the keep "
                      "rule 3 of step 2 drops 50 row(s).", answer)
        self.assertIn("ask again what to keep", answer)
        self.assertFalse(self.saved_while_waiting)

    def test_the_rule_typed_again_is_saved_by_the_final_run(self):
        self.assertNotIn("may no longer hold",
                         self.said["keep3 again screen"])
        self.assertIn("_merge == 2: 50", self.said["keep3 again screen"])
        self.assertIn("(final run)", self.said["final"])
        self.assertIn(f"saved: {self.durable}", self.said["final"])
        self.assertTrue(self.durable.exists())
        blob = json.loads((self.out / assembly.JSON_NAME).read_text())
        self.assertEqual({"merge1": 0, "merge2": 50, "merge3": 250},
                         educ_counts(blob, "keep_counts"))
        self.assertEqual("assembled", blob["status"])
        self.assertNotIn("changed after the keep rule",
                         blob["review_reason"])


if __name__ == "__main__":
    unittest.main()
