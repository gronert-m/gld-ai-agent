"""The two faults the second check found on 2026-09-18, and their fixes.

1. The prep chat saved the assembled dataset from a keep rule that the
   person typed before Stata counted the step. set_merge_keep kept such
   a rule with no keep_counts, keep_problems skipped it, and the next
   run_assembly_do was a final run that saved at once. keep_problems now
   lists such a rule as "not counted". run_assembly_do then runs a check
   run that saves nothing, and its answer tells the agent to show the
   counts and to ask for the rule again.

2. assembly.do failed at its last line when a person ran it by hand
   before a final run had created the save folder: r(603). Stata now
   creates the folder. assembly.do holds one "capture mkdir" line for
   each level of the durable save folder, right before the final save.
   The guard takes those lines out with the final save, and the runner
   adds its own "capture mkdir" lines for the levels that are missing,
   so Stata creates the folder in a guarded run too. Python creates no
   folder of the save.

The fake Stata writes the log real Stata writes. The real-Stata class is
skipped on a machine without Stata. No model and no network.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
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

import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import prep_tools  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402

STATA = stata_exec.find_stata_exe()
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")

# The counts real Stata 19 writes for the four-dataset survey when step 2
# keeps 3 and step 3 keeps 1 2 3 from the first run on: 50 persons have
# no household, and after keep 3 at step 2 their 50 education rows are
# _merge == 2 at step 3.
RULES_APPLIED = {"1": {"APPEND": 150, "ROWS": 300},
                 "2": {"MERGE1": 50, "MERGE2": 0, "MERGE3": 250,
                       "ROWS": 300, "KEPT": 250},
                 "3": {"MERGE1": 0, "MERGE2": 50, "MERGE3": 250,
                       "ROWS": 300, "KEPT": 300}}
SCRIPT = {"master_rows": 150, "final": [300, 17], "counts": RULES_APPLIED}


def four_plan() -> dict:
    """The plan of the four-dataset survey, as build_plan gives it."""
    return {"master": "persons_jan.dta",
            "steps": [{"n": 1, "operation": "append",
                       "input": "persons_feb.dta"},
                      {"n": 2, "operation": "merge", "input": "hh.dta",
                       "key": ["hhid"], "expected": "m:1"},
                      {"n": 3, "operation": "merge", "input": "educ.dta",
                       "key": ["hhid", "pid", "month"], "expected": "1:1"}]}


def counted(plan: dict, keeps: dict | None = None) -> dict:
    """A check run of ``plan`` with RULES_APPLIED as its counts."""
    return {"ok": True, "saves": False,
            "steps": [{"n": 1, "added": 150, "rows": 300}]
            + [{"n": int(n), "merge1": c["MERGE1"], "merge2": c["MERGE2"],
                "merge3": c["MERGE3"], "rows": c["ROWS"], "kept": c["KEPT"]}
               for n, c in RULES_APPLIED.items() if n != "1"],
            "keeps": keeps or {}, "final": {"rows": 300, "columns": 17},
            "shape_fingerprint": assembly.plan_fingerprint(plan, keep=False)}


def chat_calls(chat, calls):
    """Run the chat calls in order. Returns {name: answer, name + " screen":
    what the panel printed}."""
    said = {}
    for name, call in calls:
        with contextlib.redirect_stdout(io.StringIO()) as shown:
            said[name] = call()
        said[name + " screen"] = shown.getvalue()
    return said


# ---------------------------------------------------------------------------
# 1. a keep rule typed before Stata counted its step
# ---------------------------------------------------------------------------


class TestARuleTypedBeforeTheCount(unittest.TestCase):
    """keep_problems, the note and the review reason, both directions."""

    def test_a_rule_with_no_counts_is_listed_as_not_counted(self):
        plan = four_plan()
        plan["steps"][1]["keep"] = [3]
        wanted = {2: {"kind": "not counted", "typed_from": None,
                      "keep": (3,)}}
        self.assertEqual(wanted, assembly.keep_problems(plan, None))
        # A run that counted the step does not confirm the rule either:
        # nobody saw those counts when the rule was typed.
        self.assertEqual(wanted, assembly.keep_problems(
            plan, counted(plan, {"2": [3]})))

    def test_a_merge_with_no_rule_is_not_listed(self):
        plan = four_plan()
        self.assertEqual({}, assembly.keep_problems(plan, None))
        self.assertEqual({}, assembly.keep_problems(plan, counted(plan)))

    def test_a_rule_typed_from_counts_that_hold_is_not_listed(self):
        plan = four_plan()
        plan["steps"][1]["keep"] = [3]
        plan["steps"][1]["keep_counts"] = {"merge1": 50, "merge2": 0,
                                           "merge3": 250}
        self.assertEqual({}, assembly.keep_problems(
            plan, counted(plan, {"2": [3]})))

    def test_the_note_gives_the_counts_and_asks_for_the_rule_again(self):
        plan = four_plan()
        plan["steps"][1]["keep"] = [3]
        rows, notes = assembly.screen(plan, counted(plan, {"2": [3]}), [])
        row = next(row for row in rows if row["input"] == "hh.dta")
        self.assertTrue(row["note"], rows)
        note = notes[row["note"] - 1]
        self.assertIn("The keep rule 3 of step 2 was typed before Stata "
                      "counted this step. This run counted 50, 0 and 250 "
                      "row(s) with _merge == 1, 2 and 3.", note)
        self.assertIn("set_merge_keep", note)

    def test_a_rule_typed_from_the_counts_gets_no_such_note(self):
        plan = four_plan()
        plan["steps"][1]["keep"] = [3]
        plan["steps"][1]["keep_counts"] = {"merge1": 50, "merge2": 0,
                                           "merge3": 250}
        _, notes = assembly.screen(plan, counted(plan, {"2": [3]}), [])
        self.assertFalse(any("typed before Stata counted" in note
                             for note in notes), notes)

    def test_the_review_reason_names_the_rule(self):
        plan = four_plan()
        plan["steps"][1]["keep"] = [3]
        result = dict(plan, stata={"check_run": None, "final_run": None})
        self.assertIn("1 keep rule(s) typed before Stata counted the step",
                      assembly.needs_review(result))


class TestThePrepChatCountsBeforeItSaves(unittest.TestCase):
    """The checker's case: prep ran with no Stata run, the person set the
    keep rules with set_merge_keep, and run_assembly_do saved at once. Now
    that run is a check run that saves nothing and names the steps. After
    the rules are typed again from its counts, the final run saves.
    Real Stata when it is installed, the fake with the same counts
    otherwise."""

    @classmethod
    def setUpClass(cls):
        from test_prep_chat import Keyboard, assemble  # noqa: PLC0415

        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        built = assemble(root)
        cls.survey = built["survey"]
        cls.out = built["out"]
        cls.status_before = built["result"]["stata"]["status"]
        chat = prep_tools.PrepTools(cls.survey, metadata_dir=cls.out)
        exe = STATA or str(stata_fakes.fake_exe(root / "fake", SCRIPT))
        cls.durable = (stata_run.durable_save_dir(cls.survey)
                       / assembly.DATA_NAME)
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=exe):
            cls.said = chat_calls(chat, (
                ("keep2", lambda: chat.set_merge_keep(
                    2, "3", confirm=Keyboard("yes"))),
                ("keep3", lambda: chat.set_merge_keep(
                    3, "1 2 3", confirm=Keyboard("yes"))),
                ("blind", lambda: chat.run_assembly_do(
                    confirm=Keyboard("yes")))))
            cls.saved_after_blind = cls.durable.exists()
            cls.blob_after_blind = json.loads(
                (cls.out / assembly.JSON_NAME).read_text())
            # CHANGED (2026-09-19, one folder for prep): the prep agent
            # records its runs in the prep log, where it used the data log.
            cls.entry_after_blind = [
                json.loads(line) for line in
                (cls.out / "prep_log.jsonl").read_text().splitlines()][-1]
            cls.said.update(chat_calls(chat, (
                ("keep2 again", lambda: chat.set_merge_keep(
                    2, "3", confirm=Keyboard("yes"))),
                ("keep3 again", lambda: chat.set_merge_keep(
                    3, "1 2 3", confirm=Keyboard("yes"))),
                ("final", lambda: chat.run_assembly_do(
                    confirm=Keyboard("yes"))))))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_no_stata_run_came_before_the_rules(self):
        self.assertEqual("no_stata", self.status_before)

    def test_the_panel_says_the_next_run_only_counts(self):
        screen = self.said["keep2 screen"]
        self.assertIn("Stata has not counted this step for the plan as it "
                      "stands.", screen)
        self.assertIn("run_assembly_do runs a check run", screen)

    def test_the_answer_of_set_merge_keep_says_check_run(self):
        answer = self.said["keep3"]
        self.assertIn("check run", answer)
        self.assertIn("typed before Stata counted", answer)
        self.assertNotIn("runs the final run and saves", answer)

    def test_the_run_is_a_check_run_that_saves_nothing(self):
        screen = self.said["blind screen"]
        self.assertIn("as a check run", screen)
        self.assertNotIn("SAVE the assembled dataset", screen)
        answer = self.said["blind"]
        self.assertIn("(check run)", answer)
        self.assertIn("The check run saves no dataset.", answer)
        self.assertFalse(self.saved_after_blind)
        self.assertEqual("check run", self.entry_after_blind["which_run"])
        self.assertEqual("checked", self.blob_after_blind["status"])
        self.assertEqual("", self.blob_after_blind["saved"])

    def test_the_answer_names_each_step_and_its_counts(self):
        answer = self.said["blind"]
        self.assertIn("NOT COUNTED: The keep rule 3 of step 2 was typed "
                      "before Stata counted this step. This run counted 50, "
                      "0 and 250 row(s) with _merge == 1, 2 and 3.", answer)
        self.assertIn("NOT COUNTED: The keep rule 1 2 3 of step 3 was typed "
                      "before Stata counted this step. This run counted 0, "
                      "50 and 250 row(s) with _merge == 1, 2 and 3.", answer)
        self.assertIn("Next: show the person the counts of step(s) 2, 3, "
                      "ask what to keep", answer)
        self.assertIn("set_merge_keep", answer)

    def test_the_rules_typed_again_are_saved_by_the_final_run(self):
        """The control: after the rules are typed from Stata's counts, the
        next run saves."""
        self.assertIn("runs the final run and saves",
                      self.said["keep3 again"])
        self.assertIn("With keep 1 2 3, 300 row(s) of this step stay.",
                      self.said["keep3 again screen"])
        final = self.said["final"]
        self.assertIn("(final run)", final)
        self.assertIn(f"saved: {self.durable}", final)
        self.assertTrue(self.durable.is_file())
        blob = json.loads((self.out / assembly.JSON_NAME).read_text())
        self.assertEqual("assembled", blob["status"])
        educ = next(step for step in blob["steps"]
                    if step["input"] == "educ.dta")
        self.assertEqual({"merge1": 0, "merge2": 50, "merge3": 250},
                         educ["keep_counts"])
        self.assertNotIn("typed before Stata counted", blob["review_reason"])


# ---------------------------------------------------------------------------
# 2. Stata creates the save folder
# ---------------------------------------------------------------------------


def four_do_text(save_dir: Path, raw: Path = Path("/raw")) -> str:
    plan = four_plan()
    for step in plan["steps"]:
        step["reason"] = "the fixture's own step"
    plan["steps"][1]["keep"] = [3]
    plan["steps"][2]["keep"] = [1, 2, 3]
    return assembly.do_file_text(plan, raw, save_dir, "ASM_2026_LFS",
                                 stamp="-")


class TestTheDoFileCreatesItsSaveFolder(unittest.TestCase):
    """The lines of assembly.do, and what the guard does with them.

    CHANGED (2026-09-19, one folder for prep and the template's locals).
    The save folder is Work/harmonization-prep/assembly, where it was
    Work/harmonization-readiness/assembly. The do-file names it through
    the path_prep local, built from the GLD template's chunks, where it
    named it through the `out' local. So each of the three levels gets a
    capture mkdir in the locals: the Work folder, path_prep and
    path_prep/assembly. Each test says what its assertion checks now.
    """

    save_dir = Path("/surveys/ASM/ASM_A_GLD/Work/harmonization-prep/"
                    "assembly")

    def test_each_level_gets_a_capture_mkdir_right_before_the_save(self):
        import template_locals  # noqa: PLC0415

        text = four_do_text(self.save_dir)
        lines = text.splitlines()
        at = lines.index(stata_run.FINAL_SAVE)
        self.assertEqual(
            ["capture mkdir \"`server'/`level_1'/`level_2_harm'/Work\"",
             "capture mkdir \"`path_prep'\"",
             "capture mkdir \"`path_prep'/assembly\""], lines[at - 3:at])
        # The three levels, as Stata expands the locals.
        found, problem = template_locals.folders(text)
        self.assertEqual("", problem)
        self.assertEqual("/surveys/ASM/ASM_A_GLD/Work/harmonization-prep",
                         found["path_prep"])
        self.assertEqual("/surveys/ASM/ASM_A_GLD/Work", template_locals.expand(
            "`server'/`level_1'/`level_2_harm'/Work", found))
        self.assertEqual(3, sum("mkdir" in line and not line.startswith("*")
                                for line in lines))

    def test_a_folder_outside_the_work_layout_gets_one_mkdir(self):
        """CHANGED (2026-09-19). A save folder outside a Work layout had one
        mkdir, for `out'. It has the two of path_prep and path_prep/
        assembly now, and still no Work line."""
        lines = four_do_text(Path("/elsewhere/assembly")).splitlines()
        at = lines.index(stata_run.FINAL_SAVE)
        self.assertEqual(stata_run.mkdir_lines(), lines[at - 2:at])
        self.assertFalse(lines[at - 3].startswith("capture mkdir"))

    def test_the_guard_takes_the_lines_out_and_the_rest_lints_clean(self):
        code, refusal = stata_run.code_to_run(four_do_text(self.save_dir))
        self.assertEqual("", refusal)
        self.assertNotIn("capture mkdir", code)
        self.assertNotIn(stata_run.FINAL_SAVE, code)
        self.assertEqual([], stata_exec.lint(code))
        self.assertIn("keep if inlist(_merge, 1, 2, 3)", code)

    def test_a_mkdir_anywhere_else_is_still_refused(self):
        """The other direction: only the block right above the final save
        is taken out. The same lines in another place stay, and the lint
        refuses them."""
        text = four_do_text(self.save_dir)
        lines = text.splitlines()
        at = lines.index(stata_run.FINAL_SAVE)
        block = lines[at - 3:at]
        opened = next(number for number, line in enumerate(lines)
                      if line.startswith("use "))
        for planted in (['capture mkdir "/tmp/elsewhere"'], block):
            moved = lines[:opened + 1] + planted + lines[opened + 1:]
            code, refusal = stata_run.code_to_run("\n".join(moved))
            self.assertEqual("", code)
            self.assertIn("mkdir creates folders outside the scratch",
                          refusal)

    def test_a_block_that_names_another_folder_is_refused(self):
        # CHANGED (2026-09-19): the Work line is written in the template's
        # locals, so the test replaces that line with another folder.
        text = four_do_text(self.save_dir).replace(
            'capture mkdir "`server\'/`level_1\'/`level_2_harm\'/Work"\n',
            'capture mkdir "/surveys/other"\n')
        self.assertIn('capture mkdir "/surveys/other"', text)
        code, refusal = stata_run.code_to_run(text)
        self.assertEqual("", code)
        self.assertIn("mkdir creates folders outside the scratch", refusal)


class TestTheRunnerCreatesTheSaveFolderInStata(unittest.TestCase):
    """run_guarded with save_to. The fake Stata runs as its own process
    behind the real guard."""

    def run_guarded(self, script: dict):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        survey = fixtures.build(Path(tmp.name))
        target = stata_run.durable_save_dir(survey) / assembly.DATA_NAME
        household = fixtures.stata_dir(survey) / "hh.dta"
        exe = stata_fakes.fake_exe(Path(tmp.name) / "fake",
                                   dict(script, copy_from=str(household)))
        code = f'use "{household.as_posix()}", clear\n'
        ran = stata_exec.run_guarded(survey, code, str(exe), save_to=target)
        return ran, target, Path(ran["staged_do"]).read_text()

    def test_python_creates_no_folder_of_the_save(self):
        """The fake creates no folder here, so a folder that exists after
        the run was made by Python."""
        ran, target, staged = self.run_guarded({"no_mkdir": True})
        self.assertFalse(target.parent.exists())
        self.assertIsNone(ran["saved_to"])
        # CHANGED (2026-09-19, one folder for prep). The test also asserted
        # that the level above the save folder did not exist, and the
        # runner created the two missing levels, harmonization-readiness
        # and assembly. The level above is harmonization-prep now, the
        # folder of every prep output. The Stata scratch sits in it, so the
        # guard creates it before Stata starts, as the prep run itself
        # does. The save folder, assembly, is still created by Stata alone,
        # and the runner writes its one line.
        self.assertTrue(target.parent.parent.is_dir())
        self.assertIn(f'* The runner adds this save.', staged)
        self.assertIn(f'capture mkdir "{target.parent.as_posix()}"\n'
                      f'save "{target.as_posix()}", replace\n', staged)

    def test_stata_creates_the_folder_and_saves(self):
        """The control: Stata honors the lines, and the save lands."""
        ran, target, _ = self.run_guarded({})
        self.assertEqual(str(target), ran["saved_to"])
        self.assertTrue(target.is_file())

    def test_a_save_that_fails_after_the_last_step_is_named_so(self):
        """A folder Stata cannot create makes the save fail with r(603)
        after the GLD_FINAL line. The sentence names the save, not the
        last merge."""
        outcome = {"ok": False, "saves": True, "r_codes": [603],
                   "last_step": 3, "final": {"rows": 300, "columns": 17},
                   "not_unique": None,
                   "error_lines": ["file /x/assembled.dta could not be "
                                   "opened", "r(603);"]}
        said = assembly.failure_sentence(four_plan(), outcome)
        self.assertIn("Stata stopped at the save of the assembled dataset, "
                      "after step 3, with r(603).", said)
        self.assertNotIn("(merge educ.dta)", said)


# ---------------------------------------------------------------------------
# a by-hand run of assembly.do in real Stata
# ---------------------------------------------------------------------------


def batch_stata(do_path: Path, cwd: Path) -> str:
    """Run one do-file in batch Stata, outside the guard. Returns the log."""
    cwd.mkdir(parents=True, exist_ok=True)
    subprocess.run([STATA, "-b", "do", str(do_path)], cwd=cwd,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=300, check=False)
    return (cwd / (do_path.stem + ".log")).read_text(errors="replace")


@needs_stata
class TestAByHandRunInRealStata(unittest.TestCase):
    """The checker's case: prep ran with no Stata run, every keep rule is
    set, and a person runs assembly.do by hand in batch Stata. The save
    folder does not exist yet. A second fresh survey takes the guarded
    way: a check run and a final run through run_assembly_do."""

    @classmethod
    def setUpClass(cls):
        from test_prep_chat import Keyboard, assemble  # noqa: PLC0415

        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)

        built = assemble(root / "byhand")
        survey, out = built["survey"], built["out"]
        chat = prep_tools.PrepTools(survey, metadata_dir=out)
        with contextlib.redirect_stdout(io.StringIO()):
            chat.set_merge_keep(2, "3", confirm=Keyboard("yes"))
            chat.set_merge_keep(3, "1 2 3", confirm=Keyboard("yes"))
        cls.save_dir = stata_run.durable_save_dir(survey)
        cls.missing_before = [level for level in (
            cls.save_dir.parents[1], cls.save_dir.parent, cls.save_dir)
            if not level.exists()]
        cls.do_text = (out / assembly.DO_NAME).read_text()
        cls.log = batch_stata(out / assembly.DO_NAME, root / "byhand-cwd")

        built = assemble(root / "guarded")
        cls.guarded_survey, out = built["survey"], built["out"]
        cls.guarded_target = (stata_run.durable_save_dir(cls.guarded_survey)
                              / assembly.DATA_NAME)
        chat = prep_tools.PrepTools(cls.guarded_survey, metadata_dir=out)
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=STATA):
            cls.said = chat_calls(chat, (
                ("keep2", lambda: chat.set_merge_keep(
                    2, "3", confirm=Keyboard("yes"))),
                ("keep3", lambda: chat.set_merge_keep(
                    3, "1 2 3", confirm=Keyboard("yes"))),
                ("check", lambda: chat.run_assembly_do(
                    confirm=Keyboard("yes")))))
            cls.folder_after_check = cls.guarded_target.parent.exists()
            cls.said.update(chat_calls(chat, (
                ("keep2 again", lambda: chat.set_merge_keep(
                    2, "3", confirm=Keyboard("yes"))),
                ("keep3 again", lambda: chat.set_merge_keep(
                    3, "1 2 3", confirm=Keyboard("yes"))),
                ("final", lambda: chat.run_assembly_do(
                    confirm=Keyboard("yes"))))))
        scratch = stata_exec.scratch_folder(cls.guarded_survey)
        cls.staged = [path.read_text() for path in
                      sorted(scratch.glob("guarded_*.do"))]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_every_level_of_the_save_folder_was_missing(self):
        self.assertEqual(3, len(self.missing_before))
        self.assertIn("keep if inlist(_merge, 3)", self.do_text)
        self.assertIn("keep if inlist(_merge, 1, 2, 3)", self.do_text)

    def test_stata_saved_the_dataset_in_the_durable_folder(self):
        self.assertIsNone(re.search(r"(?m)^r\(\d+\);$", self.log), self.log)
        self.assertIn("GLD_FINAL ROWS 300 COLUMNS 17", self.log)
        self.assertTrue((self.save_dir / assembly.DATA_NAME).is_file())
        # CHANGED (2026-09-19, one folder for prep): the save folder is
        # Work/harmonization-prep/assembly.
        self.assertEqual(["Work", "harmonization-prep", "assembly"],
                         list(self.save_dir.parts[-3:]))

    def test_the_guarded_runs_pass_the_lint_and_run_through(self):
        check, final = self.said["check"], self.said["final"]
        self.assertIn(f"Stata ran {assembly.DO_NAME} to the end (check run).",
                      check)
        self.assertNotIn("refuse", check)
        self.assertIn(f"Stata ran {assembly.DO_NAME} to the end (final run).",
                      final)
        self.assertIn(f"saved: {self.guarded_target}", final)
        self.assertTrue(self.guarded_target.is_file())
        self.assertEqual(2, len(self.staged))

    def test_stata_created_the_folder_of_the_guarded_save(self):
        """The check run saves nothing and creates no save folder. The
        final run's staged file holds the runner's mkdir lines, and holds
        none of the do-file's own, which name the `out' local.

        CHANGED (2026-09-19): the do-file's own lines name the path_prep
        local and the Work folder in the template's locals, where they
        named `out'. None of the three reaches the staged file."""
        self.assertFalse(self.folder_after_check)
        final_staged = self.staged[-1]
        self.assertIn(f'capture mkdir "{self.guarded_target.parent.as_posix()}"'
                      f'\nsave "{self.guarded_target.as_posix()}", replace',
                      final_staged)
        for line in stata_run.mkdir_lines():
            self.assertNotIn(line, final_staged)
        self.assertNotIn("/Work\"\n", final_staged.split(
            "* The runner adds this save.")[0])
        self.assertNotIn("capture mkdir", self.staged[0])


if __name__ == "__main__":
    unittest.main()
