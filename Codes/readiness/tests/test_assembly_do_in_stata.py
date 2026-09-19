"""Tests for run_assembly_do, the only Stata in the chat.

The owner decided that Stata does every merge and that the Stata code is
what gets tested. run_assembly_do runs assembly.do in Stata behind one
typed yes and reads the log back: whether the run succeeded, and for
each merge the three _merge counts and the rows after it. When every
merge has a keep rule, Stata saves the assembled dataset in the survey's
durable Work folder. Python compares nothing and saves nothing.

No test here starts a model. The fake Stata of ``stata_fakes`` is started
by the real guard in stata_exec, reads the staged do-file, and writes the
log Stata would write, with scripted counts. One mode stops with an
error, and each mode can plant a data listing in the log.

Both directions are tested: the tool refuses what it must refuse and
asks nothing then, and a correct do-file runs and reports its counts.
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
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
REPO = CODES.parent
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import prep_tools  # noqa: E402
import readiness_chat as rc  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402
import survey_tools  # noqa: E402
from test_prep_chat import Keyboard, assemble  # noqa: E402

RETIRED = ("run_stata", "record_hypothesis", "record_outcome")

LISTING = [". list in 1/2", "     +--------------------------------+",
           f"  1. | 1001  1  {fixtures.SENTINEL_TEXT}  "
           f"{fixtures.SENTINEL_NUMBER} |",
           "     +--------------------------------+",
           f"{fixtures.SENTINEL_TEXT} {fixtures.SENTINEL_NUMBER}"]

# The counts real Stata writes for the four-dataset fixture with every
# row kept (Codes/assembly/tests/test_assembly.py, FOUR_COUNTS).
COUNTS = {
    "master_rows": 150,
    "counts": {"1": {"APPEND": 150, "ROWS": 300},
               "2": {"MERGE1": 50, "MERGE2": 0, "MERGE3": 250, "ROWS": 300,
                     "KEPT": 300},
               "3": {"MERGE1": 0, "MERGE2": 0, "MERGE3": 300, "ROWS": 300,
                     "KEPT": 300}},
    "final": [300, 17],
    "listing": LISTING,
}
MODES = {
    "match": COUNTS,
    "fail": dict(COUNTS, fail_at=3, fail_code=111,
                 fail_message="variable month not found"),
    "r459": dict(COUNTS, fail_at=2, fail_code=459,
                 fail_message="variable hhid does not uniquely identify "
                              "observations in the using data"),
    "nosave": dict(COUNTS, no_save=True),
}


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree(folder: Path) -> dict[str, str]:
    """Every file under a folder by its checksum, the run log left out.

    CHANGED (2026-09-19, one folder for prep): the prep agent writes its
    records into the prep log, so it is left out with the other two.
    """
    out = {}
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file() and not path.name.startswith(("data_log",
                                                         "doc_log",
                                                         "prep_log")):
            out[str(path.relative_to(folder))] = sha(path)
    return out


class Base(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.built = assemble(self.tmp)
        self.out = self.built["out"]
        self.survey = self.built["survey"]
        self.prep = prep_tools.PrepTools(self.survey, metadata_dir=self.out)
        # The fake Stata lives outside the folder the snapshots read.
        fakes = tempfile.TemporaryDirectory()
        self.addCleanup(fakes.cleanup)
        self.fakes = Path(fakes.name)

    def keep_all(self, rule: str = "1 3") -> None:
        """Set the rule of both merges from the counts of a check run.

        CHANGED (the helper, not an assertion). The helper set the rules
        before any Stata run. Such a rule no longer reaches a save, so a
        check run with the matching counts now comes first, and the
        person types each rule from its counts, as the owner's order
        asks."""
        self.run_tool("match")
        with redirect_stdout(io.StringIO()):
            for step in (2, 3):
                self.prep.set_merge_keep(step, rule, confirm=Keyboard("yes"))

    def run_tool(self, mode: str = "match", answer: str = "yes",
                 exe: str | None = None):
        keyboard = Keyboard(answer)
        if exe is None:
            exe = str(stata_fakes.fake_exe(self.fakes, MODES[mode], mode))
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=exe), \
                redirect_stdout(io.StringIO()):
            reply = self.prep.run_assembly_do(confirm=keyboard)
        return reply, keyboard

    def scratch(self) -> Path:
        return stata_exec.scratch_folder(self.survey)

    # CHANGED (2026-09-19, one folder for prep). The prep agent records
    # its runs, its keep rules and its declines in the prep log,
    # prep_log.jsonl, in the prep folder. The two helpers read it where
    # they read data_log.jsonl, so every assertion on the log reads it.
    def log_text(self) -> str:
        return "".join(path.read_text() for path in self.out.glob("prep_log*"))

    def last_entry(self) -> dict:
        return [json.loads(line) for line in
                (self.out / "prep_log.jsonl").read_text().splitlines()][-1]


# ---------------------------------------------------------------------------
# the stage rule: free-form Stata is gone, the Stata run belongs to prep
# ---------------------------------------------------------------------------


class TestTheStageRule(Base):

    def tools(self, stage: str):
        # CHANGED (2026-09-19): the chat reads the prep reports from its
        # prep folder, prep_dir.
        return rc.build_tools(self.out, None, survey_root=self.survey,
                              stage=stage, prep_dir=self.out)

    def test_the_retired_verbs_are_mounted_in_neither_stage(self):
        for stage in ("readiness", "prep"):
            names = {t["name"] for t in self.tools(stage)[0]}
            for name in RETIRED + ("test_assembly_do", "run_assembly"):
                self.assertNotIn(name, names, f"{name} in {stage}")

    def test_the_retired_verbs_are_refused_in_both_stages(self):
        """CHANGED. The reply named test_assembly_do; it names
        run_assembly_do now."""
        for stage in ("readiness", "prep"):
            _, dispatch = self.tools(stage)
            for name in RETIRED:
                answer = dispatch(name, {"code": "describe"})
                self.assertEqual(rc.RETIRED_STATA_REPLY, answer,
                                 f"{name} in {stage}")
                self.assertIn("run_assembly_do", answer)
                self.assertIn("measure_key", answer)

    def test_the_survey_tools_no_longer_carry_them(self):
        names = {s["name"] for s in survey_tools.tool_schemas()}
        for name in RETIRED:
            self.assertNotIn(name, names)
            self.assertFalse(hasattr(survey_tools.SurveyTools, name), name)

    def test_the_stata_run_and_the_keep_rule_are_refused_in_readiness(self):
        tools, dispatch = self.tools("readiness")
        for name in ("run_assembly_do", "set_merge_keep"):
            self.assertNotIn(name, {t["name"] for t in tools})
            self.assertEqual(rc.PREP_STAGE_REPLY, dispatch(name, {}))

    def test_the_stata_run_is_mounted_and_gated_in_prep(self):
        tools, dispatch = self.tools("prep")
        self.assertIn("run_assembly_do", {t["name"] for t in tools})
        self.assertIn("run_assembly_do", prep_tools.GATED_NAMES)
        self.assertIn("run_assembly_do", rc.GATED_TOOLS)
        keyboard = Keyboard("no")
        exe = str(stata_fakes.fake_exe(self.fakes, COUNTS))
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=exe), \
                mock.patch.object(prep_tools.ui, "ask", keyboard), \
                redirect_stdout(io.StringIO()):
            answer = dispatch("run_assembly_do", {})
        self.assertIn("did not confirm", answer)
        self.assertEqual(1, len(keyboard.prompts))

    def test_python_has_no_run_and_no_comparison_left(self):
        """NEW. The pandas run and the Python comparison are gone."""
        for name in ("run_assembly", "test_assembly_do"):
            self.assertFalse(hasattr(prep_tools.PrepTools, name), name)
        for name in ("compare_frames", "compare_datasets", "remeasure",
                     "TEST_DTA_NAME"):
            self.assertFalse(hasattr(prep_tools, name), name)
        for name in ("run_plan", "save_assembled"):
            self.assertFalse(hasattr(assembly, name), name)


# ---------------------------------------------------------------------------
# the refusals: each one asks nothing and runs nothing
# ---------------------------------------------------------------------------


class TestTheRefusals(Base):

    def assert_refused(self, reply: str, keyboard: Keyboard, before: dict,
                       *phrases: str):
        for phrase in phrases:
            self.assertIn(phrase, reply)
        self.assertEqual([], keyboard.prompts, "a refusal asked a question")
        self.assertFalse(self.scratch().exists(), "a refusal ran Stata")
        self.assertEqual(before, tree(self.tmp))

    def test_no_assembly_plan(self):
        empty = self.tmp / "empty-metadata"
        empty.mkdir()
        self.prep = prep_tools.PrepTools(self.survey, metadata_dir=empty)
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before, assembly.JSON_NAME,
                            "Run harmonization-prep first")

    def test_no_assembly_do(self):
        (self.out / assembly.DO_NAME).unlink()
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before, "write_assembly_do")

    def test_an_edited_do_file(self):
        do_path = self.out / assembly.DO_NAME
        do_path.write_text(do_path.read_text() + "drop wage\n")
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before,
                            "no longer matches the assembly plan",
                            "write_assembly_do")

    def test_a_do_file_that_reads_another_folder(self):
        """CHANGED (2026-09-19, the template's locals). The raw folder was
        the `raw' local. It is the template's path_in_stata now, so the
        test points that local at another folder. The assertions are the
        same, and the answer now also names the folder rule."""
        do_path = self.out / assembly.DO_NAME
        other = self.tmp / "elsewhere"
        other.mkdir()
        text = do_path.read_text()
        line = next(one for one in text.splitlines()
                    if one.startswith("local path_in_stata "))
        do_path.write_text(text.replace(
            line, f'local path_in_stata "{other.as_posix()}"'))
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before,
                            "no longer matches the assembly plan",
                            "not this survey's Data/Stata folder")

    def test_a_do_file_that_saves_on_another_folder(self):
        """NEW. A do-file whose save names another folder, the short drive
        alias for one, is refused before anything runs.

        CHANGED (2026-09-19, the template's locals). The save folder was
        the `out' local. It is "`path_prep'/assembly" now, so the test
        points path_prep at another folder. The refusal names the durable
        Work/harmonization-prep folder, where it named the durable Work
        folder."""
        do_path = self.out / assembly.DO_NAME
        other = self.tmp / "Y"
        other.mkdir()
        text = do_path.read_text()
        line = next(one for one in text.splitlines()
                    if one.startswith("local path_prep "))
        do_path.write_text(text.replace(
            line, f'local path_prep "{other.as_posix()}"'))
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before,
                            "not this survey's durable "
                            "Work/harmonization-prep folder")

    def test_a_do_file_written_for_an_older_plan(self):
        report = json.loads((self.out / assembly.JSON_NAME).read_text())
        report["prep_chat"] = {"plan_fingerprint": "x",
                               "do_file_fingerprint": "an older plan"}
        (self.out / assembly.JSON_NAME).write_text(json.dumps(report))
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before, "older plan",
                            "write_assembly_do")

    def test_stata_not_found(self):
        before = tree(self.tmp)
        reply, keyboard = self.run_tool(exe="")
        self.assert_refused(reply, keyboard, before,
                            "Stata was not found on this machine",
                            "nothing changed")

    def test_a_declined_yes_runs_nothing_and_writes_nothing(self):
        before = tree(self.tmp)
        reply, keyboard = self.run_tool(answer="no")
        self.assertIn("did not confirm", reply)
        self.assertEqual(1, len(keyboard.prompts))
        self.assertFalse(self.scratch().exists())
        self.assertEqual(before, tree(self.tmp))
        self.assertIn('"outcome": "declined"', self.log_text())

    def test_a_keep_rule_outside_the_four_forms_is_refused(self):
        before = tree(self.tmp)
        for rule in ("1", "4", "1 2", "", "yes"):
            with self.subTest(rule=rule):
                keyboard = Keyboard("yes")
                with redirect_stdout(io.StringIO()):
                    reply = self.prep.set_merge_keep(2, rule,
                                                     confirm=keyboard)
                self.assertIn("not a keep rule", reply)
                self.assertEqual([], keyboard.prompts)
        keyboard = Keyboard("yes")
        with redirect_stdout(io.StringIO()):
            reply = self.prep.set_merge_keep(1, "1 3", confirm=keyboard)
        self.assertIn("step 1 is an append", reply)
        self.assertEqual([], keyboard.prompts)
        self.assertEqual(before, tree(self.tmp))


# ---------------------------------------------------------------------------
# the panel and the run
# ---------------------------------------------------------------------------


class TestTheRun(Base):

    def test_the_panel_names_the_file_its_checksum_and_the_limits(self):
        with mock.patch.object(prep_tools.ui, "gate_confirm",
                               return_value=False) as gate:
            self.run_tool(answer="no")
        lines = "\n".join(gate.call_args.args[1])
        do_path = self.out / assembly.DO_NAME
        self.assertIn(str(do_path), lines)
        self.assertIn(sha(do_path), lines)
        self.assertIn("batch", lines)
        self.assertIn(f"{prep_tools.STATA_TIME_LIMIT_MINUTES} minutes", lines)
        self.assertIn("read-only", lines)
        self.assertIn("This run saves no dataset", lines)
        self.assertIn("_merge == 1, _merge == 2, _merge == 3", lines)

    def test_a_check_run_reports_the_counts_and_saves_nothing(self):
        reply, keyboard = self.run_tool("match")
        print("\n--- the check run answer ---\n" + reply)
        self.assertTrue(reply.startswith(
            "Stata ran assembly.do to the end (check run)."), reply)
        self.assertIn("2. merge hh.dta on hhid (m:1): _merge == 1: 50, "
                      "_merge == 2: 0, _merge == 3: 250, rows after the "
                      "merge: 300, keep: not set", reply)
        self.assertIn("1. append persons_feb.dta on hhid pid month: 150 "
                      "row(s) added, 300 row(s) after it", reply)
        self.assertIn("The check run saves no dataset.", reply)
        self.assertIn("set_merge_keep", reply)
        self.assertEqual(1, len(keyboard.prompts))
        self.assertFalse(self.prep.save_path().exists())
        entry = self.last_entry()
        self.assertEqual("assembly_do_ran", entry["kind"])
        self.assertEqual("check run", entry["which_run"])
        self.assertEqual("done", entry.get("outcome", "done"))
        # The fixture's Data folder sits inside the master folder, not at
        # the survey root, and the run still set it read-only.
        self.assertTrue(entry["readonly_applied"])
        self.assertEqual([], entry["changed_outside_work"])
        blob = json.loads((self.out / assembly.JSON_NAME).read_text())
        self.assertEqual("checked", blob["status"])
        self.assertEqual(50, assembly.run_counts(
            blob["stata"]["check_run"], 2)["merge1"])

    def test_the_final_run_saves_in_the_durable_work_folder(self):
        self.keep_all("1 3")
        reply, _ = self.run_tool("match")
        print("\n--- the final run answer ---\n" + reply)
        saved = self.prep.save_path()
        self.assertIn(f"saved: {saved}", reply)
        self.assertTrue(saved.is_file())
        self.assertEqual(stata_run.durable_save_dir(self.survey), saved.parent)
        # CHANGED (2026-09-19, one folder for prep): the save folder sits in
        # the prep folder, harmonization-prep, where it sat in
        # harmonization-readiness.
        self.assertEqual("harmonization-prep",
                         saved.parent.parent.name)
        self.assertIn("The assembled dataset holds 300 row(s) and 17 "
                      "column(s).", reply)
        self.assertIn("keep: 1 3", reply)
        blob = json.loads((self.out / assembly.JSON_NAME).read_text())
        self.assertEqual("assembled", blob["status"])
        self.assertEqual(str(saved), blob["saved"])
        self.assertEqual("final run", self.last_entry()["which_run"])

    def test_stata_runs_exactly_assembly_do_with_the_save_replaced(self):
        """The staged file is assembly.do line for line, with its final
        save taken out and the runner's own save to the durable path
        added at the end.

        CHANGED. assembly.do now holds capture mkdir lines right before
        the final save, so a run by hand creates the save folder. The
        guard takes them out with the final save, and the runner adds its
        own mkdir lines for the missing levels. The loop therefore also
        leaves out the lines of stata_run.mkdir_lines, and new assertions
        check that the do-file's lines are not staged and that the
        runner's lines come before its save."""
        self.keep_all("1 3")
        self.run_tool("match")
        staged = (self.scratch() / "fake_stata_ran.txt").read_text()
        text = (self.out / assembly.DO_NAME).read_text()
        target = self.prep.save_path()
        # CHANGED (2026-09-19, the template's locals). The mkdir lines name
        # the template's locals, where the last one named the `out' local,
        # and OUT_MKDIR is gone. The do-file's own block is three lines:
        # the Work folder, "`path_prep'" and "`path_prep'/assembly". The
        # guard takes all three out, so the same two checks hold for each.
        lines = text.splitlines()
        at = lines.index(stata_run.FINAL_SAVE)
        own = lines[at - 3:at]
        self.assertEqual(stata_run.mkdir_lines(), own[1:])
        self.assertTrue(own[0].startswith('capture mkdir "`server'))
        taken_out = [stata_run.FINAL_SAVE, *own]
        for line in lines:
            if line not in taken_out:
                self.assertIn(line, staged)
        self.assertNotIn(stata_run.FINAL_SAVE, staged)
        for line in own:
            self.assertNotIn(line, staged)
        self.assertIn(f'capture mkdir "{target.parent.as_posix()}"\n'
                      f'save "{target.as_posix()}", replace', staged)
        self.assertIn(f'save "{target.as_posix()}", replace', staged)
        self.assertIn("keep if inlist(_merge, 1, 3)", staged)

    def test_the_runner_checks_both_save_forms(self):
        for bad in ("../assembled.dta", "sub/x.dta", "x.csv"):
            with self.assertRaises(ValueError):
                stata_exec.run_guarded(self.survey, "display 1\n",
                                       "/no/stata", result_dta=bad)
        for bad in (self.tmp / "x.dta", self.out / "x.dta"):
            with self.assertRaises(ValueError):
                stata_exec.run_guarded(self.survey, "display 1\n",
                                       "/no/stata", save_to=bad)

    def test_a_failed_run_gives_the_error_code_and_the_error_line(self):
        self.keep_all("1 3")
        reply, _ = self.run_tool("fail")
        self.assertIn("Stata FAILED in the final run.", reply)
        self.assertIn("Stata stopped at step 3 (merge educ.dta) with "
                      "r(111). Stata said: variable month not found.", reply)
        self.assertIn("r(111)", reply)
        self.assertFalse(self.prep.save_path().exists())
        entry = self.last_entry()
        self.assertEqual("failed", entry["outcome"])
        self.assertEqual(3, entry["failed_step"])
        blob = json.loads((self.out / assembly.JSON_NAME).read_text())
        self.assertEqual("stata_failed", blob["status"])

    def test_a_key_that_is_not_unique_says_the_merge_is_not_appropriate(self):
        reply, _ = self.run_tool("r459")
        self.assertIn("Stata stopped at step 2 (merge hh.dta) with r(459): "
                      "the key is not unique in hh.dta, so the merge is not "
                      "appropriate.", reply)
        self.assertIn("  3. merge educ.dta on hhid pid month: not run",
                      reply)

    def test_a_run_that_writes_no_dataset_is_not_a_success(self):
        self.keep_all("1 3")
        reply, _ = self.run_tool("nosave")
        self.assertIn("did not save the assembled dataset", reply)
        self.assertIn("saved: nothing was saved", reply)

    def test_no_data_value_reaches_the_answer_or_the_log(self):
        """Every mode plants a listing with both sentinels in Stata's log.
        The log holds them; the answer, the reports and the run log do
        not."""
        self.keep_all("1 3")
        for mode in ("match", "fail", "r459", "nosave"):
            reply, _ = self.run_tool(mode)
            for sentinel in (fixtures.SENTINEL_TEXT,
                             str(fixtures.SENTINEL_NUMBER)):
                self.assertNotIn(sentinel, reply, mode)
                self.assertNotIn(sentinel, self.log_text(), mode)
                for name in (assembly.JSON_NAME, assembly.MD_NAME):
                    self.assertNotIn(sentinel,
                                     (self.out / name).read_text(), mode)
        logs = "".join(path.read_text()
                       for path in self.scratch().glob("*.log"))
        self.assertIn(fixtures.SENTINEL_TEXT, logs,
                      "the fake must plant the listing, or this proves "
                      "nothing")


# ---------------------------------------------------------------------------
# the keep rule in the chat
# ---------------------------------------------------------------------------


class TestTheKeepRuleInTheChat(Base):

    def test_the_panel_shows_the_counts_and_the_suggestion(self):
        self.run_tool("match")
        with mock.patch.object(prep_tools.ui, "gate_confirm",
                               return_value=False) as gate:
            self.prep.set_merge_keep(2, "3 1", confirm=Keyboard("no"))
        lines = "\n".join(gate.call_args.args[1])
        self.assertIn("keep 1 3: keep if inlist(_merge, 1, 3)", lines)
        self.assertIn("_merge == 1: 50, _merge == 2: 0, _merge == 3: 250",
                      lines)
        self.assertIn("With keep 1 3, 300 row(s) of this step stay.", lines)
        self.assertIn("Suggested: 1 3.", lines)

    def test_a_typed_rule_is_written_into_assembly_do(self):
        with redirect_stdout(io.StringIO()):
            reply = self.prep.set_merge_keep(2, "2,3",
                                             confirm=Keyboard("yes"))
        self.assertIn("set: step 2 keeps 2 3", reply)
        self.assertIn("Step(s) 3 still have no keep rule.", reply)
        text = (self.out / assembly.DO_NAME).read_text()
        lines = text.splitlines()
        at = lines.index("keep if inlist(_merge, 2, 3)")
        self.assertEqual("drop _merge", lines[at + 1])
        # CHANGED (2026-09-19): the raw file is read through the
        # template's path_in_stata, where it was read through `raw'.
        self.assertLess(lines.index("merge m:1 hhid using "
                                    "\"`path_in_stata'/hh.dta\""), at)
        read = json.loads(self.prep.read_assembly_plan()
                          .split("\n", 1)[1].rsplit("\n", 1)[0])
        self.assertTrue(read["assembly_do_matches_the_plan"])
        self.assertEqual("2 3", read["steps"][1]["keep"])
        self.assertEqual("not set", read["steps"][2]["keep"])
        self.assertIn('"kind": "merge_keep_set"', self.log_text())

    def test_a_plan_change_clears_the_keep_rules(self):
        self.keep_all("1 3")
        with redirect_stdout(io.StringIO()):
            reply = self.prep.set_assembly_step("drop", "hh.dta",
                                                confirm=Keyboard("yes"))
        self.assertIn("The keep rules were cleared", reply)
        blob = json.loads((self.out / assembly.JSON_NAME).read_text())
        self.assertFalse([step for step in blob["steps"]
                          if step.get("keep")])


# ---------------------------------------------------------------------------
# the prompts send the agent to Python, and to Stata only for the merge
# ---------------------------------------------------------------------------


class TestThePrompts(unittest.TestCase):

    def texts(self) -> dict[str, str]:
        _, playbook = rc.CONTRACTS["merge_playbook"]
        filename = rc.CONTRACTS["merge_playbook"][0]
        return {
            "SURVEY_ADDENDUM": rc.SURVEY_ADDENDUM,
            "prep SYSTEM_NOTE": prep_tools.SYSTEM_NOTE,
            "READINESS_STAGE_NOTE": rc.READINESS_STAGE_NOTE,
            "merge playbook": (rc.CONTRACTS_DIR / filename).read_text(),
            "merge playbook summary": playbook,
            "tool descriptions": json.dumps(
                survey_tools.tool_schemas() + prep_tools.tool_schemas()),
        }

    def test_no_prompt_names_a_retired_verb(self):
        """CHANGED. run_assembly and test_assembly_do are retired too."""
        for where, text in self.texts().items():
            for name in RETIRED + ("test_assembly_do", "run_assembly\""):
                self.assertNotIn(name, text, where)

    def test_no_prompt_sends_the_agent_to_stata_to_explore(self):
        for where, text in self.texts().items():
            for phrase in ("codebook on the candidates",
                           "Run the merge with", "describe the candidate"):
                self.assertNotIn(phrase.lower(), text.lower(), where)

    def test_the_prompts_name_the_python_tools_and_the_one_stata_run(self):
        """CHANGED. The one Stata tool the prompts name is
        run_assembly_do, and not test_assembly_do."""
        for where in ("SURVEY_ADDENDUM", "prep SYSTEM_NOTE",
                      "merge playbook"):
            text = self.texts()[where]
            for name in ("describe_datasets", "measure_key",
                         "explain_duplicates", "compare_columns",
                         "run_assembly_do"):
                self.assertIn(name, text, f"{name} missing from {where}")
            self.assertIn("free-form stata", text.lower(), where)

    def test_the_prompts_say_python_saves_no_dataset(self):
        for where in ("SURVEY_ADDENDUM", "prep SYSTEM_NOTE"):
            text = self.texts()[where].lower()
            self.assertIn("python plans and stata merges", text, where)


class TestTheCheckerHardening(unittest.TestCase):
    """Two items the checker raised on 2026-09-18."""

    def test_a_data_row_above_an_error_code_never_leaves_the_log(self):
        """CHANGED. prep_tools._error_lines moved to stata_run.error_lines,
        which the pipeline and the chat now share."""
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.log"
            log.write_text("\n".join([
                ". list in 1/1",
                "  +--------------------+",
                "  | name       wage    |",
                "  | SENTINEL_ADJ 999777 |",
                "r(9);",
                "variable hhid not found",
                "r(111);",
            ]) + "\n", encoding="utf-8")
            lines = stata_run.error_lines(log.read_text())
        joined = " ".join(lines)
        self.assertNotIn("SENTINEL_ADJ", joined)
        self.assertNotIn("999777", joined)
        self.assertIn("r(9);", lines)
        self.assertIn("variable hhid not found", lines)
        self.assertIn("r(111);", lines)

    def test_only_one_exact_stamp_line_is_left_out(self):
        good = "* Written by harmonization-prep on 2026-09-18 00:53."
        forged = "* Written by harmonization-prep on x ///"
        text = "\n".join([good, forged, "merge 1:1 hhid using x"])
        kept = prep_tools._without_stamp(text)
        self.assertNotIn(good, kept)
        self.assertIn(forged, kept)
        self.assertIn("merge 1:1 hhid using x", kept)
        twice = prep_tools._without_stamp("\n".join([good, good]))
        self.assertEqual([good], twice)


if __name__ == "__main__":
    unittest.main()
