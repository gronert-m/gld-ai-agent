"""Tests for the assembly step: the plan, the run, the do-file, the screen.

No model and no network. The classification comes from a fake adapter and
the key agent from a scripted fake runner, so every test exercises the
real master rule, the real key tools and the real pandas run.
"""
from __future__ import annotations

import contextlib
import io
import json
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
import assembly_fixtures as fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402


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

    def flat_table(self, columns, rows, justify=None, title=None):
        self.tables.append((list(columns), rows, justify, title))

    def footnotes(self, title, notes):
        self.notes.append((title, list(notes)))

    def styled(self, text, style="", wrap=True):
        self.lines.append(text)


def assemble(root: Path, builder, master_folder: str, answer: dict, *,
             yes: bool = True, order=None, out: Path | None = None):
    """Build a survey, classify it, find its keys, and assemble it."""
    survey = builder(root)
    stata = survey / master_folder / "Data" / "Stata"
    out = out or (root / f"out-{survey.name}")
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(answer))
    reader = key_tools.DatasetReader(stata)
    session = key_agent.KeySession(reader, reader.names())
    runner = fakes.GreedySearch(session, order=order)
    result = assembly.run(survey.name, stata, out, classification, runner,
                          records=records, confirm=lambda lines: yes,
                          reader=reader, session=session)
    return result, out, stata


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

    def test_the_run_measured_every_step(self):
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual(300, self.result["run"]["rows"])
        measured = {s["input"]: s for s in self.result["run"]["steps"]}
        self.assertEqual(150, measured["persons_feb.dta"]["rows_added"])
        self.assertEqual(300, measured["educ.dta"]["matched_rows"])
        self.assertEqual(0, measured["educ.dta"]["unmatched_master_rows"])
        self.assertEqual(250, measured["hh.dta"]["matched_rows"])
        self.assertEqual(50, measured["hh.dta"]["unmatched_master_rows"])
        self.assertEqual(0, measured["hh.dta"]["duplicates_created"])
        self.assertTrue(measured["hh.dta"]["cardinality_held"])


class TestTheScreenByException(unittest.TestCase):
    """A note means a person has to look. A step with nothing wrong says
    nothing at all."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build, fixtures.MASTER_FOLDER,
            fixtures.CLASSIFICATION_ANSWER)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def row(self, name: str) -> dict:
        return next(r for r in self.result["rows"] if r["input"] == name)

    def test_a_clean_merge_gets_no_note(self):
        self.assertEqual(0, self.row("educ.dta")["note"])
        self.assertIn("0 + 0 unmatched", self.row("educ.dta")["result"])

    def test_a_merge_with_unmatched_rows_gets_a_note(self):
        row = self.row("hh.dta")
        self.assertTrue(row["note"])
        note = self.result["notes"][row["note"] - 1]
        self.assertIn("50 row(s) of the master found no match in hh.dta",
                      note)

    def test_the_append_of_a_clean_pair_gets_no_note(self):
        self.assertEqual(0, self.row("persons_feb.dta")["note"])

    def test_the_table_has_angelos_six_columns_in_his_order(self):
        screen = RecordingUI()
        assembly.render(self.result, screen)
        columns, rows, justify, _ = screen.tables[0]
        self.assertEqual(["step", "operation", "input", "key", "result",
                          "note"], columns)
        self.assertEqual(3, len(rows))
        self.assertEqual("right", justify["note"])

    def test_the_note_cell_is_empty_when_there_is_nothing_to_say(self):
        """CHANGED. The cells were ["", "", "[1]"] and they are now
        ["", "[1]", ""]. The plan merges the coarsest level first, so
        hh.dta is step 2 and educ.dta is step 3. The same one step
        carries the same one note."""
        screen = RecordingUI()
        assembly.render(self.result, screen)
        _, rows, _, _ = screen.tables[0]
        cells = [row[5] for row in rows]
        self.assertEqual(["", "[1]", ""], cells)
        self.assertEqual("hh.dta", rows[1][2][0])

    def test_the_number_in_the_cell_picks_out_that_steps_note(self):
        screen = RecordingUI()
        assembly.render(self.result, screen)
        _, rows, _, _ = screen.tables[0]
        _, notes = screen.notes[0]
        marked = next(row for row in rows if row[5])
        number = int(marked[5].strip("[]"))
        self.assertIn("hh.dta", notes[number - 1])

    def test_the_master_is_named_above_the_table(self):
        screen = RecordingUI()
        assembly.render(self.result, screen)
        self.assertTrue(any("persons_jan.dta" in line
                            for line in screen.lines))

    def test_the_real_ui_prints_the_table_and_the_notes(self):
        """Against Codes/readiness/ui.py itself, in plain mode."""
        import ui  # noqa: PLC0415

        ui.force_plain()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            assembly.render(self.result, ui)
        text = buffer.getvalue()
        for word in ("step", "operation", "input", "key", "result", "note",
                     "persons_feb.dta", "educ.dta", "hh.dta", "[1]",
                     "found no match"):
            self.assertIn(word, text)

    def test_the_json_and_the_markdown_carry_the_same_table(self):
        data = json.loads((self.out / assembly.JSON_NAME).read_text())
        markdown = (self.out / assembly.MD_NAME).read_text()
        self.assertEqual(self.result["rows"], data["rows"])
        for row in data["rows"]:
            self.assertIn(f"`{row['input']}`", markdown)
        self.assertIn(f"## Notes ({len(data['notes'])})", markdown)
        for number, note in enumerate(data["notes"], 1):
            self.assertIn(f"{number}. {note}", markdown)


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

    def commands(self) -> list[str]:
        return [line.strip() for line in self.text.splitlines()
                if line.strip() and not line.strip().startswith("*")]

    def test_the_do_file_text_matches_the_steps(self):
        """Same steps, same order, same keys. A do-file that says
        anything else produces a different dataset in Stata than the one
        the run measured, and nobody would see the difference.

        CHANGED. The two merge lines changed places. The plan merges the
        coarsest level first, so the household file comes before the
        education file. Both keys and both cardinalities are the ones
        this test always asked for, and the assembled dataset is the
        same 300 rows.
        """
        wanted = ['use "`raw\'/persons_jan.dta", clear',
                  'append using "`raw\'/persons_feb.dta"',
                  'merge m:1 hhid using "`raw\'/hh.dta"',
                  'merge 1:1 hhid pid month using "`raw\'/educ.dta"',
                  'save "`out\'/assembled.dta", replace']
        commands = self.commands()
        for line in wanted:
            self.assertIn(line, commands)
        self.assertEqual([commands.index(line) for line in wanted],
                         sorted(commands.index(line) for line in wanted))

    def test_every_step_has_a_comment_that_says_what_it_does(self):
        for step in self.result["steps"]:
            with self.subTest(step=step["n"]):
                self.assertIn(f"* Step {step['n']}.", self.text)
                self.assertIn(step["input"], self.text)

    def test_the_merge_reads_its_own_result(self):
        self.assertEqual(2, self.text.count("tabulate _merge"))
        self.assertEqual(2, self.text.count("drop _merge"))

    def test_the_widened_key_is_said_where_it_happens(self):
        self.assertIn("After the appends the key of the master is hhid pid "
                      "month.", self.text)

    def test_the_do_file_is_written_even_when_the_run_is_declined(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, out, _ = assemble(
                Path(tmp), fixtures.build, fixtures.MASTER_FOLDER,
                fixtures.CLASSIFICATION_ANSWER, yes=False)
            written = Path(result["do_file"])
            self.assertEqual(assembly.DO_NAME, written.name)
            text = written.read_text()
        self.assertEqual("planned", result["status"])
        self.assertIn("merge m:1 hhid using", text)


class TestTheSaveGate(unittest.TestCase):
    """The saved dataset needs the typed yes. Nothing else does."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_the_saved_file_appears_only_after_the_yes(self):
        result, out, _ = assemble(self.root, fixtures.build,
                                  fixtures.MASTER_FOLDER,
                                  fixtures.CLASSIFICATION_ANSWER, yes=False)
        self.assertEqual("planned", result["status"])
        self.assertEqual("", result["saved"])
        self.assertFalse((out / assembly.DATA_NAME).exists())
        self.assertTrue((out / assembly.JSON_NAME).is_file())
        self.assertTrue((out / assembly.DO_NAME).is_file())
        self.assertEqual({"status": "declined"}, result["run"])

    def test_the_yes_runs_the_plan_and_saves_the_dataset(self):
        result, out, _ = assemble(self.root, fixtures.build,
                                  fixtures.MASTER_FOLDER,
                                  fixtures.CLASSIFICATION_ANSWER, yes=True)
        self.assertEqual("assembled", result["status"])
        self.assertTrue((out / assembly.DATA_NAME).is_file())
        self.assertEqual(str(out / assembly.DATA_NAME), result["saved"])

    def test_the_saved_dataset_holds_the_assembled_rows(self):
        result, out, _ = assemble(self.root, fixtures.build,
                                  fixtures.MASTER_FOLDER,
                                  fixtures.CLASSIFICATION_ANSWER)
        frame, _ = key_tools._read_dta(out / assembly.DATA_NAME)
        self.assertEqual(300, len(frame))
        for column in ("hhid", "pid", "month", "educy", "region"):
            self.assertIn(column, list(frame.columns))

    def test_with_no_keyboard_nothing_runs_and_nothing_is_saved(self):
        """confirm is None: a scheduled run has no keyboard, and silence
        is never consent."""
        survey = fixtures.build(self.root)
        stata = fixtures.stata_dir(survey)
        out = self.root / "out"
        out.mkdir()
        records = dc.collect_facts(stata)
        classification = dc.classify(
            survey.name, records, out,
            FakeAdapter(fixtures.CLASSIFICATION_ANSWER))
        reader = key_tools.DatasetReader(stata)
        session = key_agent.KeySession(reader, reader.names())
        result = assembly.run(survey.name, stata, out, classification,
                              fakes.GreedySearch(session), records=records,
                              reader=reader, session=session)
        self.assertEqual("planned", result["status"])
        self.assertFalse((out / assembly.DATA_NAME).exists())

    def test_a_stale_sweep_takes_the_assembled_dataset_too(self):
        result, out, _ = assemble(self.root, fixtures.build,
                                  fixtures.MASTER_FOLDER,
                                  fixtures.CLASSIFICATION_ANSWER)
        removed = assembly.remove_stale_outputs(out)
        self.assertEqual(sorted(assembly.OUTPUT_NAMES), sorted(removed))
        self.assertFalse((out / assembly.DATA_NAME).exists())


class TestThePeriodOrder(unittest.TestCase):
    def test_the_append_runs_in_period_order_and_not_by_file_name(self):
        """By the alphabet the files are april, february, january. By the
        period they are january, february, april. An append that follows
        the file name puts April's rows in front of January's."""
        with tempfile.TemporaryDirectory() as tmp:
            result, _, _ = assemble(Path(tmp), fixtures.build_three_slices,
                                    "SLI_2026_LFS_V01_M",
                                    fixtures.SLICE_ANSWER)
        self.assertEqual("persons_january.dta", result["master"])
        self.assertEqual(["persons_february.dta", "persons_april.dta"],
                         [s["input"] for s in result["steps"]])
        self.assertTrue(result["period_order_read"])
        self.assertEqual(450, result["run"]["rows"])


class TestTheTypeMismatch(unittest.TestCase):
    """A code held as text on one side and as a number on the other
    matches nothing, and the merge reports every row unmatched while the
    data is perfectly fine."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_type_mismatch,
            "TYP_2026_LFS_V01_M", fixtures.TYPE_MISMATCH_ANSWER)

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

    def test_the_run_fixes_it_and_the_merge_matches(self):
        measured = self.result["run"]["steps"][0]
        self.assertEqual(["hhid"], measured["fixed_columns"])
        self.assertEqual(40, measured["matched_rows"])
        self.assertEqual(0, measured["unmatched_master_rows"])
        self.assertEqual(0, measured["unmatched_using_rows"])

    def test_the_note_says_what_was_fixed(self):
        note = self.result["notes"][0]
        self.assertIn("hhid", note)
        self.assertIn("text on one side and a number on the other", note)
        self.assertIn("leading zeros", note)

    def test_a_mismatch_the_plan_could_not_predict_is_found_at_the_join(self):
        """A fix on an earlier step changes the running master, so a
        later join can meet a mismatch that was not there when the plan
        was built. The plan compares each using file against the master
        FILE and cannot see it."""
        import pandas as pd

        left = pd.DataFrame({"hhid": ["01", "02"], "a": [1, 2]})
        right = pd.DataFrame({"hhid": [1, 2], "b": [3, 4]})
        late = assembly._late_fixes(left, right, ["hhid"], [])
        self.assertEqual(["hhid"], [fix["column"] for fix in late])
        self.assertTrue(late[0]["type_mismatch"])
        self.assertEqual([], assembly._late_fixes(left, right, ["hhid"],
                                                  [{"column": "hhid"}]))

    def test_that_mismatch_gets_a_note_that_names_the_do_file(self):
        step = {"n": 1, "operation": "merge", "input": "hh.dta",
                "key": ["hhid"], "expected": "m:1", "fixes": []}
        measured = {"n": 1, "fixes_the_plan_did_not_predict": ["hhid"],
                    "matched_rows": 10, "unmatched_master_rows": 0,
                    "unmatched_using_rows": 0, "cardinality_held": True}
        said = assembly._step_sentences(step, measured, None)
        self.assertEqual(1, len(said))
        self.assertIn("the plan did not predict", said[0])
        self.assertIn(assembly.DO_NAME, said[0])

    def test_the_do_file_makes_both_sides_text_before_the_merge(self):
        text = Path(self.result["do_file"]).read_text()
        self.assertIn("tempfile using1", text)
        self.assertIn("tostring hhid, replace format(%05.0f)", text)
        self.assertIn('merge 1:m hhid using "`using1\'"', text)


class TestASecondJoinOnAPaddedKey(unittest.TestCase):
    """Three files on one key column. The first join makes the master
    text and pads it to five digits. The second join meets that padded
    master with the same code held as a number. A padding width measured
    against the master FILE is stale by then, and the second join matches
    nothing while the data is perfectly fine."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_zero_padded,
            "ZER_2026_LFS_V01_M", fixtures.ZERO_PADDED_ANSWER)
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_master_is_the_numeric_file_and_the_order_is_fixed(self):
        self.assertEqual("dwell.dta", self.result["master"])
        self.assertEqual(["hh.dta", "persons.dta"],
                         [s["input"] for s in self.result["steps"]])

    def test_the_second_join_matches_every_row(self):
        second = self.result["run"]["steps"][1]
        self.assertEqual("persons.dta", second["input"])
        self.assertEqual(40, second["matched_rows"])
        self.assertEqual(0, second["unmatched_master_rows"])
        self.assertEqual(0, second["unmatched_using_rows"])
        self.assertEqual(40, self.result["run"]["rows"])

    def test_the_plan_carries_the_fix_into_the_later_step(self):
        """The do-file has to give Stata the same instruction the run
        gave pandas, so the carried fix belongs in the plan."""
        second = self.result["steps"][1]
        self.assertEqual(["hhid"], [f["column"] for f in second["fixes"]])
        self.assertEqual(5, second["fixes"][0]["width"])
        self.assertTrue(second["fixes"][0]["carried"])
        self.assertEqual([], self.result["run"]["steps"][1]
                         ["fixes_the_plan_did_not_predict"])

    def test_the_do_file_pads_the_key_on_the_later_step_too(self):
        """Each step writes the block twice, once for the using file and
        once for the master. Two steps make four."""
        self.assertEqual(4, self.text.count(
            "tostring hhid, replace format(%05.0f)"))
        self.assertIn('merge 1:m hhid using "`using2\'"', self.text)

    def test_the_do_file_pads_a_side_that_is_text_already(self):
        """A column that is text already is never touched by tostring.
        Without the second half of the block Stata joins "01001" against
        "1001" and matches nothing, while the run matched everything."""
        self.assertIn('replace hhid = string(real(hhid), "%05.0f") '
                      "if real(hhid) < .", self.text)

    def test_the_saved_dataset_keeps_the_padded_key(self):
        frame, _ = key_tools._read_dta(self.out / assembly.DATA_NAME)
        self.assertEqual(40, len(frame))
        self.assertEqual("01001", sorted(frame["hhid"].astype(str))[0])

    def test_a_stale_width_inside_a_planned_fix_is_raised(self):
        """A later file can hold the same code as plain text. The plan
        predicts a type mismatch of width 0 there, because it compares
        that file against the master FILE, which is still a number. The
        width has to come up to the one the earlier step padded to."""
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
        self.assertIn("The join then matched 40 row(s).", note)


class TestTheNoteComesFromTheRun(unittest.TestCase):
    """The plan compares two FILES before anything runs. How many values
    line up in that comparison is not how many rows the join matched. A
    note that reports the first number as if it were the second tells a
    person the opposite of what happened."""

    def step(self) -> dict:
        return {"n": 1, "operation": "merge", "input": "hh.dta",
                "key": ["hhid"], "expected": "m:1",
                "fixes": [{"column": "hhid", "type_mismatch": True,
                           "leading_zero_mismatch": False, "width": 0,
                           "distinct_values_shared": 0,
                           "distinct_values_shared_as_text": 20}]}

    def test_the_note_reports_the_rows_the_join_matched(self):
        measured = {"n": 1, "matched_rows": 0, "unmatched_master_rows": 20,
                    "unmatched_using_rows": 40, "cardinality_held": True}
        said = assembly._step_sentences(self.step(), measured, None)
        self.assertIn("The join then matched 0 row(s).", said[0])
        self.assertNotIn("20 distinct value(s)", " ".join(said))

    def test_a_plan_that_was_not_run_says_so(self):
        said = assembly._step_sentences(self.step(), None, None)
        self.assertIn("The plan was not run.", said[0])
        self.assertIn("the two files hold 20 distinct value(s) of hhid in "
                      "common", said[0])


class TestTheLateFix(unittest.TestCase):
    """What the plan could not predict, measured on the frames as they
    are at the moment of the join."""

    def frames(self):
        import pandas as pd  # noqa: PLC0415

        return pd.DataFrame({"hhid": ["01001", "01002"], "a": [1, 2]}), \
            pd.DataFrame({"hhid": ["1001", "1002"], "b": [3, 4]})

    def test_two_text_sides_where_only_one_carries_leading_zeros(self):
        """A padded master against the same code held as plain text. The
        types agree, so a test that only reads the types finds nothing
        and the join matches nothing."""
        left, right = self.frames()
        late = assembly._late_fixes(left, right, ["hhid"], [])
        self.assertEqual(["hhid"], [fix["column"] for fix in late])
        self.assertFalse(late[0]["type_mismatch"])
        self.assertTrue(late[0]["leading_zero_mismatch"])
        self.assertEqual(5, late[0]["width"])

    def test_the_fix_then_makes_the_two_sides_match(self):
        left, right = self.frames()
        assembly._apply_fixes(left, right,
                              assembly._late_fixes(left, right, ["hhid"], []))
        self.assertEqual(["01001", "01002"], list(right["hhid"]))

    def test_two_sides_that_line_up_raise_nothing(self):
        import pandas as pd  # noqa: PLC0415

        left = pd.DataFrame({"hhid": ["01001"], "a": [1]})
        right = pd.DataFrame({"hhid": ["01001"], "b": [2]})
        self.assertEqual([], assembly._late_fixes(left, right, ["hhid"], []))

    def test_a_stale_width_from_the_plan_is_measured_again_at_the_join(self):
        """The plan wrote width 0, because it compared this file against
        the master FILE and not against the padded master."""
        left, right = self.frames()
        assembly._apply_fixes(left, right, [{"column": "hhid", "width": 0}])
        self.assertEqual(["01001", "01002"], list(right["hhid"]))

    def test_a_key_that_is_not_a_number_is_never_padded(self):
        """Padding "AB12" to five characters would invent a value."""
        import pandas as pd  # noqa: PLC0415

        left = pd.DataFrame({"hhid": ["01001", "AB12"], "a": [1, 2]})
        right = pd.DataFrame({"hhid": ["AB12", "1001"], "b": [3, 4]})
        assembly._apply_fixes(left, right, [{"column": "hhid", "width": 5}])
        self.assertEqual(["01001", "AB12"], list(left["hhid"]))
        self.assertEqual(["AB12", "01001"], list(right["hhid"]))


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
            order={"people.dta": ["hhid"]})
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
        """CHANGED. The merge reads the using file from a tempfile now
        and not from the raw folder. region is in both files, so the
        do-file renames the using file's copy before the join and puts
        it back only on a row the master does not have. The merge is
        still m:1 and still on hhid."""
        self.assertIn('use "`raw\'/hh.dta", clear', self.text)
        self.assertIn('merge m:1 hhid using "`using1\'"', self.text)
        self.assertNotIn("merge 1:1", self.text)

    def test_the_run_holds_the_cardinality_the_plan_named(self):
        measured = self.result["run"]["steps"][0]
        self.assertTrue(measured["cardinality_held"])
        self.assertEqual(60, measured["matched_rows"])


class TestADatasetThatCannotBeJoined(unittest.TestCase):
    def test_it_is_left_out_of_the_plan_with_its_reason(self):
        """hh.dta is given only region to key on, so no key is found for
        it. The plan says so rather than joining on a column that
        identifies nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            result, out, _ = assemble(
                Path(tmp), fixtures.build, fixtures.MASTER_FOLDER,
                fixtures.CLASSIFICATION_ANSWER,
                order={"hh.dta": ["region"]})
            markdown = (out / assembly.MD_NAME).read_text()
        self.assertEqual(["educ.dta"],
                         [s["input"] for s in result["steps"]
                          if s["operation"] == "merge"])
        left = result["left_out"]
        self.assertEqual(["hh.dta"], [g["dataset"] for g in left])
        self.assertIn("region", left[0]["reason"])
        row = next(r for r in result["rows"] if r["input"] == "hh.dta")
        self.assertEqual("left out", row["operation"])
        self.assertTrue(row["note"])
        self.assertIn("left out of the plan",
                      result["notes"][row["note"] - 1])
        self.assertIn("left out of the plan", markdown)

    def test_the_do_file_says_which_dataset_it_could_not_join(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _, _ = assemble(
                Path(tmp), fixtures.build, fixtures.MASTER_FOLDER,
                fixtures.CLASSIFICATION_ANSWER,
                order={"hh.dta": ["region"]})
            text = Path(result["do_file"]).read_text()
        self.assertIn("* hh.dta is left out of the plan", text)
        self.assertNotIn('using "`raw\'/hh.dta"', text)


DUPLICATED_ANSWER = {"datasets": [
    {"file": "people.dta", "classification": "labor",
     "concepts": ["wage payment", "area of residence", "household keys"],
     "note": "Three rows per household."}]}


class TestWhenNoPlanIsBuilt(unittest.TestCase):
    """One dataset, and its best key leaves 40 duplicate rows. There is
    no step, so no note can ride on one. Angelo asked for the duplicates
    that remain after the best key, and this is the run where they are
    the only thing there is to see."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_duplicated,
            "DUP_2026_LFS_V01_M", DUPLICATED_ANSWER)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_run_built_no_plan(self):
        self.assertEqual("no_plan", self.result["status"])
        self.assertEqual([], self.result["steps"])
        self.assertEqual([], self.result["rows"])

    def test_the_duplicates_that_remain_are_in_the_notes(self):
        self.assertEqual(1, len(self.result["notes"]))
        self.assertIn("keeps 40 duplicate row(s) after the best key",
                      self.result["notes"][0])

    def test_the_note_says_the_duplicates_are_whole_copies(self):
        """Three identical rows per household: the 40 duplicates are
        records to drop, and no key column could ever split them."""
        self.assertIn("Of those, 40 row(s) repeat another row whole.",
                      self.result["notes"][0])

    def test_the_screen_shows_them_although_there_is_no_table(self):
        screen = RecordingUI()
        assembly.render(self.result, screen)
        self.assertEqual([], screen.tables)
        self.assertEqual(1, len(screen.notes))
        self.assertIn("40 duplicate row(s)", screen.notes[0][1][0])
        self.assertTrue(any("no plan" in line for line in screen.lines))

    def test_the_markdown_shows_them_too(self):
        markdown = (self.out / assembly.MD_NAME).read_text()
        self.assertIn("No plan was built", markdown)
        self.assertIn("keeps 40 duplicate row(s)", markdown)

    def test_the_board_reason_names_what_a_person_must_look_at(self):
        self.assertIn("still duplicated after the best key",
                      self.result["review_reason"])

    def test_the_evidence_of_every_dataset_reaches_the_notes(self):
        """No step means no note can ride on one, and the master may be
        the dataset with no key at all. The duplicates of the OTHER
        datasets still have to be said."""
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

    def test_the_do_file_saves_nothing_when_there_is_nothing_to_assemble(self):
        """A do-file that opens the master and saves it under another
        name produces an assembled.dta that nothing was assembled into."""
        text = Path(self.result["do_file"]).read_text()
        self.assertNotIn("save ", text)
        self.assertIn("nothing to assemble and nothing to save", text)
        self.assertIn('use "`raw\'/people.dta", clear', text)


class TestTheNoteSaysWhyTheDuplicatesAreThere(unittest.TestCase):
    """A key that still leaves duplicates gets a note with the reason:
    the rows that repeat another row whole and the rows that share the
    key only because a key column is missing."""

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
        self.assertEqual(1, rows[0]["note"])
        self.assertIn("people.dta keeps 7 duplicate row(s)", notes[0])
        self.assertIn("Of those, 2 row(s) have no value in hhid, and 5 "
                      "row(s) share the key with a row that differs from "
                      "them.", notes[0])

    def test_a_record_from_before_the_reason_keeps_the_count_alone(self):
        """A plan written before the field existed is still read by the
        prep chat. Its record keeps the old sentence, and a record beside
        it that carries the field gets the reason."""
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
    """A household file, a person roster and a job roster.

    Every merge is decided against the RUNNING master and not against the
    master file on disk. A 1:m step makes the running master repeat its
    key, so a second 1:m step decided against the file is really m:m: it
    pairs every record of a household with every person of that
    household and invents rows neither file holds. The truth is 60 rows,
    one per record.
    """

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_household_person_job,
            "HPJ_2026_LFS_V01_M", fixtures.HOUSEHOLD_PERSON_JOB_ANSWER)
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
        """The job roster meets a master that already carries pid, so the
        join is on hhid pid. On hhid alone it would be m:m."""
        self.assertEqual(["hhid"], self.step("persons.dta")["key"])
        self.assertEqual(["hhid", "pid"], self.step("jobs.dta")["key"])
        self.assertEqual("1:m", self.step("persons.dta")["expected"])
        self.assertEqual("1:m", self.step("jobs.dta")["expected"])

    def test_the_assembled_dataset_holds_one_row_per_record(self):
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual(60, self.result["run"]["rows"])
        frame, _ = key_tools._read_dta(self.out / assembly.DATA_NAME)
        self.assertEqual(60, len(frame))

    def test_every_row_carries_the_age_of_the_person_its_pid_names(self):
        """The fault the row count alone does not show. A join on hhid
        pairs the age of one person with the line number of another."""
        frame, _ = key_tools._read_dta(self.out / assembly.DATA_NAME)
        wrong = [(int(row["hhid"]), int(row["pid"]), int(row["age"]))
                 for _, row in frame.iterrows()
                 if int(row["age"]) != fixtures.hpj_age(int(row["hhid"]),
                                                        int(row["pid"]))]
        self.assertEqual([], wrong)

    def test_the_screen_says_the_60_rows_and_asks_for_nothing(self):
        row = next(r for r in self.result["rows"] if r["input"] == "jobs.dta")
        self.assertIn("60 rows now", row["result"])
        self.assertEqual(0, row["note"])
        self.assertEqual("", self.result["review_reason"])

    def test_the_do_file_merges_on_the_same_keys_in_the_same_order(self):
        """Stata refuses merge 1:m when the master repeats the key, so a
        do-file built on the master file stops with r(459)."""
        commands = [line.strip() for line in self.text.splitlines()
                    if line.strip() and not line.strip().startswith("*")]
        wanted = ['use "`raw\'/hh.dta", clear',
                  'merge 1:m hhid using "`raw\'/persons.dta"',
                  'merge 1:m hhid pid using "`raw\'/jobs.dta"',
                  'save "`out\'/assembled.dta", replace']
        for line in wanted:
            self.assertIn(line, commands)
        self.assertEqual([commands.index(line) for line in wanted],
                         sorted(commands.index(line) for line in wanted))


class TestAStepThatWouldBeManyToMany(unittest.TestCase):
    """Two rosters that do not nest. One of them can be merged onto the
    household master. The second one meets a master that already repeats
    hhid, and a join of two files that both repeat the key invents rows
    that neither file holds."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_two_rosters,
            "TWO_2026_LFS_V01_M", fixtures.TWO_ROSTERS_ANSWER)
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_second_roster_is_left_out_with_its_reason(self):
        self.assertEqual(["dwell.dta"],
                         [s["input"] for s in self.result["steps"]])
        self.assertEqual(["persons.dta"],
                         [g["dataset"] for g in self.result["left_out"]])
        reason = self.result["left_out"][0]["reason"]
        self.assertIn("m:m", reason)
        self.assertIn("hhid", reason)

    def test_nothing_from_a_cross_product_is_saved(self):
        """30 households, 20 of which hold two dwellings: 20 matched rows
        and 20 households with no dwelling. The m:m join would have made
        120."""
        self.assertEqual(40, self.result["run"]["rows"])
        frame, _ = key_tools._read_dta(self.out / assembly.DATA_NAME)
        self.assertEqual(40, len(frame))
        self.assertNotIn("pid", list(frame.columns))

    def test_the_do_file_holds_no_step_stata_refuses(self):
        self.assertEqual(1, self.text.count("merge "))
        self.assertIn('merge 1:m hhid using "`raw\'/dwell.dta"', self.text)
        self.assertIn("* persons.dta is left out of the plan", self.text)
        self.assertNotIn('using "`raw\'/persons.dta"', self.text)

    def test_the_screen_and_the_board_say_which_dataset_is_left_out(self):
        row = next(r for r in self.result["rows"]
                   if r["input"] == "persons.dta")
        self.assertEqual("left out", row["operation"])
        self.assertIn("m:m", self.result["notes"][row["note"] - 1])
        self.assertIn("left out of the plan", self.result["review_reason"])

    def test_a_step_that_turns_m_to_m_at_the_join_does_not_run(self):
        """The plan is built from the keys the agent measured. When the
        data turns out worse than the plan, the run has to stop the step
        rather than invent rows."""
        survey = fixtures.build_two_rosters(Path(self._tmp.name) / "again")
        stata = survey / "TWO_2026_LFS_V01_M" / "Data" / "Stata"
        reader = key_tools.DatasetReader(stata)
        plan = {"master": "dwell.dta", "append_key": ["hhid"],
                "steps": [{"n": 1, "operation": "merge",
                           "input": "persons.dta", "key": ["hhid"],
                           "expected": "1:m", "fixes": [],
                           "columns_in_both": []}]}
        run_result = assembly.run_plan(plan, reader)
        measured = run_result["steps"][0]
        self.assertTrue(measured["did_not_run"])
        self.assertIn("m:m", measured["error"])
        self.assertEqual(20, run_result["rows"])
        self.assertEqual("ran_with_errors", run_result["status"])
        said = assembly._step_sentences(plan["steps"][0], measured, None)
        self.assertIn("The step did not run", said[0])


class TestTheUsingFilesColumns(unittest.TestCase):
    """A column both files carry, and rows only the using file holds.

    The master's value wins where the master has a row. Where the master
    has no row at all, the using file's value is kept, because an empty
    cell beside a source that holds a value is wrong data.
    """

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build_using_only_rows,
            "ONL_2026_LFS_V01_M", fixtures.USING_ONLY_ROWS_ANSWER)
        cls.text = Path(cls.result["do_file"]).read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def frame(self):
        frame, _ = key_tools._read_dta(self.out / assembly.DATA_NAME)
        return frame

    def test_the_plan_names_the_column_both_files_carry(self):
        self.assertEqual(["region"],
                         self.result["steps"][0]["columns_in_both"])

    def test_a_matched_row_keeps_the_masters_value(self):
        frame = self.frame()
        matched = frame[frame["hhid"] < 1001 + fixtures.ONLY_HOUSEHOLDS_IN_HH]
        self.assertEqual(40, len(matched))
        self.assertEqual({float(fixtures.ONLY_MASTER_REGION)},
                         set(matched["region"].astype(float)))

    def test_a_row_only_the_using_file_holds_takes_its_value(self):
        frame = self.frame()
        only = frame[frame["hhid"] >= 1001 + fixtures.ONLY_HOUSEHOLDS_IN_HH]
        self.assertEqual(10, len(only))
        self.assertEqual(0, int(frame["region"].isna().sum()))
        self.assertEqual({float(fixtures.ONLY_USING_REGION)},
                         set(only["region"].astype(float)))

    def test_the_run_counts_the_rows_it_filled(self):
        measured = self.result["run"]["steps"][0]
        self.assertEqual({"region": 10},
                         measured["columns_filled_from_the_using_file"])

    def test_the_note_names_the_column_and_the_rows(self):
        row = self.result["rows"][0]
        note = self.result["notes"][row["note"] - 1]
        self.assertIn("The column region is in both files.", note)
        self.assertIn("10 row(s) took region from persons.dta.", note)

    def test_the_do_file_does_what_the_run_does(self):
        """A do-file that lets Stata drop the using file's region writes
        an empty cell where the run wrote a value."""
        self.assertIn("rename region _u1_region", self.text)
        self.assertIn("replace region = _u1_region if _merge == 2",
                      self.text)
        self.assertIn("drop _u1_region", self.text)
        self.assertLess(self.text.index("replace region = _u1_region"),
                        self.text.index("drop _merge"))


class TestAColumnBothFilesStoreDifferently(unittest.TestCase):
    """A shared column held as a number here and text there is left
    alone. Filling it would rewrite every row of the master as text, and
    Stata refuses the same replace with r(109)."""

    def assemble_it(self, master_is_text: bool):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        result, out, _ = assemble(
            Path(tmp.name),
            lambda root: fixtures.build_shared_type_mismatch(
                root, master_is_text=master_is_text),
            "MIX_2026_LFS_V01_M", fixtures.SHARED_TYPE_MISMATCH_ANSWER)
        frame, _ = key_tools._read_dta(out / assembly.DATA_NAME)
        return result, frame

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
                # The values AND the type. A fill from the other file
                # turns a number column into text, so every row of the
                # master would read "7.0" in place of the number 7.
                self.assertEqual({kept}, set(matched["region"]))
                self.assertEqual(master_is_text,
                                 frame["region"].dtype == object)

    def test_the_note_says_why_the_rows_stay_empty(self):
        result, _ = self.assemble_it(False)
        row = result["rows"][0]
        note = result["notes"][row["note"] - 1]
        self.assertIn("The column region is in both files, and the two "
                      "files store it differently", note)
        self.assertIn("stays empty in region", note)

    def test_the_do_file_does_not_replace_that_column(self):
        result, _ = self.assemble_it(False)
        text = Path(result["do_file"]).read_text()
        self.assertNotIn("rename region", text)
        self.assertNotIn("replace region", text)
        self.assertIn("store it differently", text)


class TestTheBoundary(unittest.TestCase):
    """No data value may reach the model, the JSON, the Markdown or the
    screen."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.result, cls.out, _ = assemble(
            Path(cls._tmp.name), fixtures.build, fixtures.MASTER_FOLDER,
            fixtures.CLASSIFICATION_ANSWER)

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
        text = json.dumps(self.result, default=str)
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)
        self.assertNotIn("frame", self.result["run"])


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
        result, out, _ = assemble(self.root, fixtures.build_four_columns,
                                  "FOU_2026_LFS_V01_M",
                                  {"datasets": [
                                      {"file": "roster.dta",
                                       "classification": "all-in-one",
                                       "concepts": ["age", "wage payment",
                                                    "household and person "
                                                    "keys"],
                                       "note": "The whole survey."}]})
        self.assertEqual("no_plan", result["status"])
        self.assertEqual([], result["steps"])
        self.assertIn("nothing to assemble", result["reason"])
        self.assertTrue((out / assembly.DO_NAME).is_file())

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
        result, _, _ = assemble(self.root, fixtures.build,
                                fixtures.MASTER_FOLDER,
                                fixtures.CLASSIFICATION_ANSWER)
        self.assertIn("unmatched rows", result["review_reason"])


if __name__ == "__main__":
    unittest.main()
