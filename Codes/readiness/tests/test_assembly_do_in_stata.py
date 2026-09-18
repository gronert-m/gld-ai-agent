"""Tests for test_assembly_do, the only Stata left in the chat.

Angelo did not want to type yes for Stata code that only described a
file. The chat now explores with the Python tools, which ask nothing, and
Stata runs one file at the end: assembly.do, through test_assembly_do.

No test here starts Stata or a model. A fake Stata, a small Python script,
reads the staged do-file the guard wrote, finds the one save the runner
added, and writes a dataset there. Each mode of the fake changes that
dataset in one way, so the comparison meets a match, a changed column, a
lost row and a failed run.

Both directions are tested: the tool refuses what it must refuse and asks
nothing then, and a correct do-file passes with "match".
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

import pandas as pd  # noqa: E402

import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import prep_tools  # noqa: E402
import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402
from test_prep_chat import Keyboard, assemble  # noqa: E402

RETIRED = ("run_stata", "record_hypothesis", "record_outcome")

FAKE_STATA = '''
import pathlib
import re
import sys

import pyreadstat

MODE = {mode!r}
SOURCE = {source!r}

do_file = pathlib.Path(sys.argv[-1])
text = do_file.read_text()
log = do_file.with_suffix(".log")
pathlib.Path("fake_stata_ran.txt").write_text(text)
if MODE == "fail":
    log.write_text(
        ". merge 1:1 hhid pid month using x\\n"
        "SENTINEL_LEAK 424242\\n"
        "variable month not found\\n"
        "r(111);\\n"
        "\\n"
        "end of do-file\\n"
        "r(111);\\n")
    sys.exit(0)
target = re.findall(r'^save "([^"]+)", replace$', text, re.M)[-1]
frame, _ = pyreadstat.read_dta(SOURCE)
if MODE == "change":
    frame.loc[frame.index[:5], "wage"] = frame["wage"].iloc[:5] + 1
if MODE == "drop_rows":
    frame = frame.iloc[3:].reset_index(drop=True)
pyreadstat.write_dta(frame, target)
log.write_text("end of do-file\\n")
'''


def fake_stata(folder: Path, mode: str, source: Path) -> Path:
    """A fake Stata executable: a shell wrapper around a Python script."""
    script = folder / f"fake_stata_{mode}.py"
    script.write_text(FAKE_STATA.format(mode=mode, source=str(source)))
    wrapper = folder / f"fake_stata_{mode}.sh"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
    wrapper.chmod(0o755)
    return wrapper


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree(folder: Path) -> dict[str, str]:
    """Every file under a folder by its checksum, the run log left out."""
    out = {}
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file() and not path.name.startswith(("data_log",
                                                         "doc_log")):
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
        self.python_dta = self.out / assembly.DATA_NAME
        # The fake Stata lives outside the folder the snapshots read.
        fakes = tempfile.TemporaryDirectory()
        self.addCleanup(fakes.cleanup)
        self.fakes = Path(fakes.name)

    def run_tool(self, mode: str = "match", answer: str = "yes",
                 exe: str | None = None):
        keyboard = Keyboard(answer)
        if exe is None:
            exe = str(fake_stata(self.fakes, mode, self.python_dta))
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=exe), \
                redirect_stdout(io.StringIO()):
            reply = self.prep.test_assembly_do(confirm=keyboard)
        return reply, keyboard

    def scratch(self) -> Path:
        return prep_tools.stata_exec.scratch_folder(self.survey)

    def log_text(self) -> str:
        return "".join(path.read_text() for path in self.out.glob("data_log*"))


# ---------------------------------------------------------------------------
# the stage rule: free-form Stata is gone, the test belongs to prep
# ---------------------------------------------------------------------------


class TestTheStageRule(Base):

    def tools(self, stage: str):
        return rc.build_tools(self.out, None, survey_root=self.survey,
                              stage=stage)

    def test_the_retired_verbs_are_mounted_in_neither_stage(self):
        for stage in ("readiness", "prep"):
            names = {t["name"] for t in self.tools(stage)[0]}
            for name in RETIRED:
                self.assertNotIn(name, names, f"{name} in {stage}")

    def test_the_retired_verbs_are_refused_in_both_stages(self):
        for stage in ("readiness", "prep"):
            _, dispatch = self.tools(stage)
            for name in RETIRED:
                answer = dispatch(name, {"code": "describe"})
                self.assertEqual(rc.RETIRED_STATA_REPLY, answer,
                                 f"{name} in {stage}")
                self.assertIn("test_assembly_do", answer)
                self.assertIn("measure_key", answer)

    def test_the_survey_tools_no_longer_carry_them(self):
        names = {s["name"] for s in survey_tools.tool_schemas()}
        for name in RETIRED:
            self.assertNotIn(name, names)
            self.assertFalse(hasattr(survey_tools.SurveyTools, name), name)

    def test_the_test_is_refused_in_readiness(self):
        tools, dispatch = self.tools("readiness")
        self.assertNotIn("test_assembly_do", {t["name"] for t in tools})
        self.assertEqual(rc.PREP_STAGE_REPLY,
                         dispatch("test_assembly_do", {}))

    def test_the_test_is_mounted_and_gated_in_prep(self):
        tools, dispatch = self.tools("prep")
        self.assertIn("test_assembly_do", {t["name"] for t in tools})
        self.assertIn("test_assembly_do", prep_tools.GATED_NAMES)
        self.assertIn("test_assembly_do", rc.GATED_TOOLS)
        keyboard = Keyboard("no")
        exe = str(fake_stata(self.fakes, "match", self.python_dta))
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=exe), \
                mock.patch.object(prep_tools.ui, "ask", keyboard), \
                redirect_stdout(io.StringIO()):
            answer = dispatch("test_assembly_do", {})
        self.assertIn("did not confirm", answer)
        self.assertEqual(1, len(keyboard.prompts))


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

    def test_no_assembled_dataset_from_python(self):
        self.python_dta.unlink()
        before = tree(self.tmp)
        reply, keyboard = self.run_tool(
            exe=str(fake_stata(self.fakes, "match", self.out / "gone.dta")))
        self.assert_refused(reply, keyboard, before, "run_assembly",
                            "no assembled dataset from Python")

    def test_an_edited_do_file(self):
        do_path = self.out / assembly.DO_NAME
        do_path.write_text(do_path.read_text() + "drop wage\n")
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before,
                            "no longer matches the assembly plan",
                            "write_assembly_do")

    def test_a_do_file_that_reads_another_folder(self):
        do_path = self.out / assembly.DO_NAME
        other = self.tmp / "elsewhere"
        other.mkdir()
        text = do_path.read_text()
        raw = prep_tools._do_file_folders(text)["raw"]
        do_path.write_text(text.replace(f'local raw "{raw}"',
                                        f'local raw "{other.as_posix()}"'))
        before = tree(self.tmp)
        reply, keyboard = self.run_tool()
        self.assert_refused(reply, keyboard, before,
                            "no longer matches the assembly plan")

    def test_a_do_file_written_for_an_older_plan(self):
        report = json.loads((self.out / assembly.JSON_NAME).read_text())
        report["prep_chat"] = {"plan_fingerprint": "x",
                               "do_file_fingerprint": "an older plan",
                               "assembled_fingerprint": prep_tools.fingerprint(
                                   prep_tools.plan_of(report))}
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
        self.assertIn(prep_tools.TEST_DTA_NAME, lines)
        self.assertIn("writes nothing else", lines)

    def test_a_matching_dataset_answers_match(self):
        python_before = sha(self.python_dta)
        reply, keyboard = self.run_tool("match")
        print("\n--- the match answer ---\n" + reply)
        self.assertTrue(reply.startswith("match:"), reply)
        self.assertEqual(1, len(keyboard.prompts))
        self.assertEqual(python_before, sha(self.python_dta))
        self.assertTrue((self.scratch() / prep_tools.TEST_DTA_NAME).is_file())
        entry = [json.loads(line) for line in
                 (self.out / "data_log.jsonl").read_text().splitlines()][-1]
        self.assertEqual("assembly_do_tested", entry["kind"])
        self.assertEqual("match", entry["verdict"])
        # The fixture's Data folder sits inside the master folder, not at
        # the survey root, and the run still set it read-only.
        self.assertTrue(entry["readonly_applied"])
        self.assertGreater(entry["readonly_paths"], 0)
        self.assertEqual([], entry["changed_outside_work"])

    def test_the_runner_takes_only_a_plain_file_name_for_its_save(self):
        for bad in ("../assembled.dta", "sub/x.dta", "x.csv"):
            with self.assertRaises(ValueError):
                prep_tools.stata_exec.run_guarded(
                    self.survey, "display 1\n", "/no/stata",
                    result_dta=bad)

    def test_stata_runs_exactly_assembly_do_with_the_save_redirected(self):
        self.run_tool("match")
        staged = (self.scratch() / "fake_stata_ran.txt").read_text()
        text = (self.out / assembly.DO_NAME).read_text()
        final_save = f'save "`out\'/{assembly.DATA_NAME}", replace'
        for line in text.splitlines():
            if line != final_save:
                self.assertIn(line, staged)
        self.assertNotIn(final_save, staged)
        target = (self.scratch() / prep_tools.TEST_DTA_NAME).resolve()
        self.assertIn(f'save "{target.as_posix()}", replace', staged)

    def test_a_changed_column_is_named_with_its_row_count(self):
        python_before = sha(self.python_dta)
        reply, _ = self.run_tool("change")
        print("\n--- the mismatch answer ---\n" + reply)
        self.assertTrue(reply.startswith("mismatch:"), reply)
        rows = len(pd.read_stata(self.python_dta))
        self.assertIn(f"rows: Stata {rows}, Python {rows}.", reply)
        self.assertIn("wage: 5 row(s)", reply)
        self.assertNotIn("contact:", reply)
        self.assertEqual(python_before, sha(self.python_dta))
        self.assertIn('"columns_differ": {"wage": 5}', self.log_text())

    def test_lost_rows_are_counted_and_the_values_are_not_compared(self):
        reply, _ = self.run_tool("drop_rows")
        rows = len(pd.read_stata(self.python_dta))
        self.assertIn(f"rows: Stata {rows - 3}, Python {rows}.", reply)
        self.assertIn("were not compared", reply)

    def test_a_failed_run_gives_the_error_code_and_the_error_lines(self):
        python_before = sha(self.python_dta)
        reply, _ = self.run_tool("fail")
        self.assertIn("Stata did not finish", reply)
        self.assertIn("r(111)", reply)
        self.assertIn("variable month not found", reply)
        self.assertEqual(python_before, sha(self.python_dta))
        self.assertIn('"verdict": "stata_failed"', self.log_text())

    def test_no_data_value_reaches_the_answer_or_the_log(self):
        for mode in ("match", "change", "drop_rows", "fail"):
            reply, _ = self.run_tool(mode)
            for sentinel in (fixtures.SENTINEL_TEXT,
                             str(fixtures.SENTINEL_NUMBER)):
                self.assertNotIn(sentinel, reply, mode)
                self.assertNotIn(sentinel, self.log_text(), mode)


# ---------------------------------------------------------------------------
# the comparison on its own
# ---------------------------------------------------------------------------


class TestTheComparison(unittest.TestCase):

    def test_empty_text_and_missing_agree_and_numbers_have_a_tolerance(self):
        python = pd.DataFrame({"hhid": [1, 2, 3],
                               "note": ["a", None, "c"],
                               "wage": [1.0 / 3, float("nan"), 2.5]})
        stata = pd.DataFrame({"hhid": [3, 1, 2],
                              "note": ["c", "a", ""],
                              "wage": [2.5, 0.3333333, float("nan")]})
        found = prep_tools.compare_frames(stata, python, ["hhid"])
        self.assertTrue(found["match"], found)

    def test_a_different_value_and_a_missing_column_are_named(self):
        python = pd.DataFrame({"hhid": [1, 2], "wage": [1.0, 2.0],
                               "extra": [1, 1]})
        stata = pd.DataFrame({"hhid": [2, 1], "wage": [2.5, 1.0]})
        found = prep_tools.compare_frames(stata, python, ["hhid"])
        self.assertFalse(found["match"])
        self.assertEqual({"wage": 1}, found["columns_differ"])
        self.assertEqual(["extra"], found["columns_only_in_python"])

    def test_the_final_key_holds_every_key_column_of_the_plan(self):
        plan = {"master_key": ["hhid", "pid"], "append_key": ["hhid", "pid",
                                                            "month"],
                "steps": [{"key": ["hhid"]}, {"key": ["hhid", "pid",
                                                  "month"]}]}
        self.assertEqual(["hhid", "pid", "month"], prep_tools.final_key(plan))


# ---------------------------------------------------------------------------
# the prompts send the agent to Python, and to Stata only at the end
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
        for where, text in self.texts().items():
            for name in RETIRED:
                self.assertNotIn(name, text, where)

    def test_no_prompt_sends_the_agent_to_stata_to_explore(self):
        for where, text in self.texts().items():
            for phrase in ("codebook on the candidates",
                           "Run the merge with", "describe the candidate"):
                self.assertNotIn(phrase.lower(), text.lower(), where)

    def test_the_prompts_name_the_python_tools_and_the_one_stata_test(self):
        for where in ("SURVEY_ADDENDUM", "prep SYSTEM_NOTE",
                      "merge playbook"):
            text = self.texts()[where]
            for name in ("describe_datasets", "measure_key",
                         "explain_duplicates", "compare_columns",
                         "test_assembly_do"):
                self.assertIn(name, text, f"{name} missing from {where}")
            self.assertIn("free-form stata", text.lower(), where)


if __name__ == "__main__":
    unittest.main()


class TestTheCheckerHardening(unittest.TestCase):
    """Two items the checker raised on 2026-09-18."""

    def test_a_data_row_above_an_error_code_never_leaves_the_log(self):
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
            lines = prep_tools._error_lines(log)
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
