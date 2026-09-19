"""Python plans and Stata merges. The tests of that rule.

The owner's words: "the testing should be done using stata not python,
and nothing should be saved using python, nor should it be saved in Y".
Y is the short drive alias prep uses for its reports on Windows.

Three groups of tests hold the rule:

- A GREP of every Python file of the pipeline: no call writes a .dta,
  and no module of the assembly step merges or appends a data frame.
- A RUN that watches the file system: the whole assembly step and every
  prep chat tool run with a trap on the Python dataset writers, and the
  only new dataset afterwards is the one Stata saved, in the durable
  Work folder.
- The THA case END TO END in real Stata: the check run, the _merge
  counts, a typed keep rule, the final run, and the save in the durable
  Work folder. It is skipped on a machine without Stata.

No model and no network.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
REPO = CODES.parent
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import link_fixtures as lf  # noqa: E402
import prep_tools  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402

STATA = stata_exec.find_stata_exe()

# A call that writes a dataset file from Python.
WRITERS = re.compile(r"\b(?:write_dta|write_sav|write_por|write_xport|"
                     r"to_stata|StataWriter\w*)\s*\(")
# A call that merges or stacks two data frames.
JOINS = re.compile(r"(?:\.merge\s*\(|\bconcat\s*\(|\.append\s*\(\s*other)")

# The one module of Codes that writes a .dta on purpose. It is the
# Nesstar-to-Stata converter: a separate tool behind its own typed yes,
# for a survey delivered in a format Stata cannot open. It is not part of
# the assembly step and never touches an assembled dataset.
CONVERTER = "Codes/tools/nesstar.py"

# The modules of the assembly step and of the prep command.
# CHANGED (2026-09-19, the duplicate step): duplicate_agent.py joins the
# list. It applies the duplicate rules in memory to count them, and the
# grep holds that it merges and stacks no frame either. The list grows;
# no module leaves it.
ASSEMBLY_MODULES = ("Codes/assembly/assembly.py",
                    "Codes/assembly/duplicate_agent.py",
                    "Codes/assembly/prep_tools.py",
                    "Codes/assembly/stata_run.py",
                    "Codes/readiness/run_harmonization_prep.py",
                    "Codes/readiness/stata_exec.py")


def pipeline_files() -> list[Path]:
    """Every Python file of Codes and wba, the tests left out."""
    found = []
    for top in (REPO / "Codes", REPO / "wba"):
        for path in sorted(top.rglob("*.py")):
            parts = set(path.relative_to(REPO).parts)
            if "tests" in parts or "__pycache__" in parts:
                continue
            found.append(path)
    return found


def code_lines(path: Path) -> list[tuple[int, str]]:
    """The lines of a file with comments cut, for the grep."""
    out = []
    for number, line in enumerate(path.read_text(encoding="utf-8",
                                                 errors="replace")
                                  .splitlines(), 1):
        out.append((number, line.split("#", 1)[0]))
    return out


def writers_in(path: Path) -> list[str]:
    return [f"{path.relative_to(REPO)}:{number}: {line.strip()}"
            for number, line in code_lines(path) if WRITERS.search(line)]


# ---------------------------------------------------------------------------
# the grep
# ---------------------------------------------------------------------------


class TestNoPythonCodeWritesADataset(unittest.TestCase):

    def test_no_module_of_codes_or_wba_writes_a_dta(self):
        found = []
        for path in pipeline_files():
            if path.relative_to(REPO).as_posix() == CONVERTER:
                continue
            found += writers_in(path)
        self.assertEqual([], found)

    def test_the_one_exception_is_the_nesstar_converter(self):
        """The grep is not blind: it finds the one writer that exists."""
        self.assertTrue(writers_in(REPO / CONVERTER))

    def test_the_grep_catches_a_writer_and_passes_a_mention(self):
        """Both directions. A call is caught, in either library. A word in
        a comment or a sentence is not a call."""
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.py"
            bad.write_text("import pyreadstat\n"
                           "pyreadstat.write_dta(frame, 'x.dta')\n"
                           "frame.to_stata('y.dta')\n")
            good = Path(tmp) / "good.py"
            good.write_text("# never call write_dta( here\n"
                            "SAID = 'Stata saves; Python has no to_stata'\n")
            self.assertEqual(2, len([line for _, line in code_lines(bad)
                                     if WRITERS.search(line)]))
            self.assertEqual([], [line for _, line in code_lines(good)
                                  if WRITERS.search(line)])

    def test_no_module_of_the_assembly_step_merges_a_data_frame(self):
        found = []
        for name in ASSEMBLY_MODULES:
            path = REPO / name
            found += [f"{name}:{number}: {line.strip()}"
                      for number, line in code_lines(path)
                      if JOINS.search(line) and "merge " not in line]
            self.assertNotIn("import pyreadstat", path.read_text(), name)
        self.assertEqual([], found)

    def test_the_pandas_run_is_gone(self):
        for name in ("run_plan", "save_assembled", "_apply_fixes",
                     "_late_fixes"):
            self.assertFalse(hasattr(assembly, name), name)
        for name in ("run_assembly", "test_assembly_do"):
            self.assertFalse(hasattr(prep_tools.PrepTools, name), name)
        self.assertNotIn("run_assembly", prep_tools.TOOL_NAMES)


# ---------------------------------------------------------------------------
# the run that watches the file system
# ---------------------------------------------------------------------------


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
    def flat_table(self, *args, **kwargs):
        pass

    def footnotes(self, *args, **kwargs):
        pass

    def styled(self, *args, **kwargs):
        pass


class Answers:
    """A fake person: typed answers in order, and every prompt kept."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt=""):
        self.prompts.append(str(prompt))
        return self.answers.pop(0) if self.answers else ""


def datasets_under(folder: Path) -> set[Path]:
    return {path.resolve() for path in Path(folder).rglob("*")
            if path.is_file() and path.suffix.lower() in (".dta", ".sav",
                                                          ".parquet")}


def files_under(folder: Path) -> set[Path]:
    return {path.resolve() for path in Path(folder).rglob("*")
            if path.is_file()}


class Trap:
    """Every Python dataset writer, replaced by a recorder that refuses."""

    def __init__(self):
        self.calls: list[str] = []

    def refuse(self, name):
        def call(*args, **kwargs):
            self.calls.append(name)
            raise AssertionError(f"Python called {name}")
        return call

    def __enter__(self):
        self.patches = [
            mock.patch.object(pyreadstat, "write_dta",
                              self.refuse("pyreadstat.write_dta")),
            mock.patch.object(pyreadstat, "write_sav",
                              self.refuse("pyreadstat.write_sav")),
            mock.patch.object(pd.DataFrame, "to_stata",
                              self.refuse("DataFrame.to_stata")),
            mock.patch.object(pd.DataFrame, "to_parquet",
                              self.refuse("DataFrame.to_parquet")),
        ]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in reversed(self.patches):
            patch.stop()
        return False


def tha_counts() -> dict:
    rows = len(lf.tha_survey_frame())
    return {"master_rows": rows,
            "counts": {"1": {"MERGE1": 0, "MERGE2": 1, "MERGE3": rows,
                             "ROWS": rows + 1, "KEPT": rows + 1}},
            "final": [rows, 12]}


def run_the_step(root: Path, exe: str, *answers: str):
    """The assembly step on the THA fixture, with Stata at ``exe``."""
    survey = lf.build_tha(root)
    stata_dir = lf.tha_stata_dir(survey)
    out = root / "Y" / "metadata"
    out.mkdir(parents=True)
    records = dc.collect_facts(stata_dir)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(lf.THA_ANSWER))
    dc.write_reports(classification, out)
    reader = key_tools.DatasetReader(stata_dir)
    session = key_agent.KeySession(reader, reader.names())
    panels: list[list[str]] = []
    ask = Answers(*answers)

    def confirm(lines):
        panels.append(list(lines))
        return True

    before_data = datasets_under(root)
    before_files = files_under(root)
    with Trap() as trap, contextlib.redirect_stdout(io.StringIO()) as shown:
        result = assembly.run(
            survey.name, stata_dir, out, classification,
            fakes.GreedySearch(session), records=records, confirm=confirm,
            ask=ask, stata=stata_run.GuardedStata(survey, exe,
                                                  stata_dir=stata_dir),
            reader=reader, session=session, survey_root=survey, ui=Quiet())
    return {"survey": survey, "out": out, "result": result, "trap": trap,
            "panels": panels, "ask": ask, "shown": shown.getvalue(),
            "before_data": before_data, "before_files": before_files}


class TestNothingPythonWritesDuringARun(unittest.TestCase):
    """The whole step and every prep chat tool, under the trap. The fake
    Stata runs as its own process behind the real guard, the way Stata
    does, and its save is the only dataset that may appear."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name) / "watched"
        cls.root.mkdir()
        exe = str(stata_fakes.fake_exe(Path(cls._tmp.name) / "fake",
                                       tha_counts()))
        cls.built = run_the_step(cls.root, exe, "1 3")
        cls.after_step = datasets_under(cls.root)
        chat = prep_tools.PrepTools(cls.built["survey"],
                                    metadata_dir=cls.built["out"])
        cls.chat_answers = []
        with Trap() as trap, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                                  return_value=exe):
            yes = Answers(*["yes"] * 10)
            cls.chat_answers += [
                chat.read_assembly_plan(), chat.read_classification(),
                chat.describe_datasets(),
                chat.measure_key(lf.THA_CROSSWALK, ["subnatid2"]),
                chat.measure_link(lf.THA_MASTER_FILE, ["cwd"],
                                  lf.THA_CROSSWALK, ["subnatid2"]),
                chat.set_assembly_step("drop", lf.THA_CROSSWALK,
                                       confirm=yes),
                chat.set_assembly_step("restore", lf.THA_CROSSWALK,
                                       key=["cwd"], using_key=["subnatid2"],
                                       confirm=yes),
                chat.write_assembly_do(confirm=yes),
                chat.run_assembly_do(confirm=yes),
                chat.set_merge_keep(1, "1 3", confirm=yes),
                chat.run_assembly_do(confirm=yes)]
        cls.chat_trap = trap
        cls.after_chat = datasets_under(cls.root)
        cls.files_after = files_under(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def durable(self) -> Path:
        return (stata_run.durable_save_dir(self.built["survey"])
                / assembly.DATA_NAME).resolve()

    def test_python_called_no_dataset_writer(self):
        self.assertEqual([], self.built["trap"].calls)
        self.assertEqual([], self.chat_trap.calls)

    def test_the_only_new_dataset_is_the_one_stata_saved(self):
        self.assertEqual("assembled", self.built["result"]["status"])
        self.assertEqual({self.durable()},
                         self.after_step - self.built["before_data"])
        self.assertEqual({self.durable()},
                         self.after_chat - self.built["before_data"])

    def test_nothing_is_saved_on_the_alias(self):
        """The reports went to Y, which stands for the alias. No dataset
        is there, and the do-file does not name it.

        CHANGED (2026-09-19, the template's locals). The do-file named the
        save folder in `local out'. It names the prep folder in path_prep,
        built from the GLD template's chunks, and saves in
        "`path_prep'/assembly". The assertion reads path_prep the way Stata
        expands it."""
        import template_locals  # noqa: PLC0415

        alias = (self.root / "Y").resolve()
        self.assertEqual(set(), {path for path in self.after_chat
                                 if alias in path.parents})
        text = (self.built["out"] / assembly.DO_NAME).read_text()
        self.assertNotIn("/Y/", text)
        found, problem = template_locals.folders(text)
        self.assertEqual("", problem)
        self.assertEqual(self.durable().parent.parent.as_posix(),
                         found["path_prep"])
        self.assertIn(stata_run.FINAL_SAVE, text)

    def test_every_other_new_file_is_a_report_a_do_file_or_a_log(self):
        new = self.files_after - self.built["before_files"]
        kinds = {path.suffix.lower() for path in new
                 if path != self.durable()}
        self.assertTrue(kinds <= {".json", ".md", ".do", ".log", ".jsonl",
                                  ".txt"}, kinds)

    def test_the_chat_ran_stata_twice_and_saved_once(self):
        answers = "\n".join(self.chat_answers)
        self.assertIn("(check run)", answers)
        self.assertIn(f"saved: {stata_run.durable_save_dir(self.built['survey']) / assembly.DATA_NAME}",
                      answers)


# ---------------------------------------------------------------------------
# the THA case end to end in real Stata
# ---------------------------------------------------------------------------


@unittest.skipUnless(STATA, "Stata is not installed here")
class TestTheThaCaseInRealStata(unittest.TestCase):
    """The THA fixture, run by real Stata: the check run reports the
    _merge counts, the person types the suggested keep rule, Stata runs
    again, and the dataset lands in the durable Work folder."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        cls.built = run_the_step(cls.root, STATA, "1 3")
        cls.result = cls.built["result"]
        cls.rows = len(lf.tha_survey_frame())

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_check_run_reports_the_merge_counts(self):
        check = self.result["stata"]["check_run"]
        self.assertTrue(check["ok"], check)
        self.assertFalse(check["saves"])
        self.assertEqual(self.rows, check["master_rows"])
        self.assertEqual({"n": 1, "merge1": 0, "merge2": 1,
                          "merge3": self.rows, "rows": self.rows + 1,
                          "kept": self.rows + 1},
                         assembly.run_counts(check, 1))

    def test_stata_agrees_with_what_the_plan_expected(self):
        step = self.result["steps"][0]
        self.assertEqual({"measured_between": lf.THA_MASTER_FILE,
                          "merge1": 0, "merge2": 1, "merge3": self.rows,
                          "cardinality": "m:1"}, step["expected_counts"])
        self.assertEqual([], assembly.differs_from_expected(
            {"master": self.result["master"], "steps": self.result["steps"]},
            self.result["stata"]["check_run"]))

    def test_the_keep_question_showed_the_counts_and_the_suggestion(self):
        shown = self.built["shown"]
        self.assertIn("_merge == 2:    1  row(s) of "
                      "changwad_subnatid2_prev.dta with no match", shown)
        self.assertIn(f"_merge == 3: {self.rows}  matched row(s)", shown)
        self.assertIn("Suggested: 1 3.", shown)
        self.assertEqual(1, len(self.built["ask"].prompts))
        self.assertIn("Type what to keep after step 1 (3, 1 3, 2 3 or "
                      "1 2 3)", self.built["ask"].prompts[0])
        self.assertEqual([1, 3], self.result["steps"][0]["keep"])

    def test_two_typed_yes_one_for_each_stata_run(self):
        panels = self.built["panels"]
        self.assertEqual(2, len(panels))
        self.assertIn("check run", panels[0][0])
        self.assertIn("SAVE", panels[1][0])
        self.assertIn(", keep 1 3", "\n".join(panels[1]))

    def test_the_final_run_saves_in_the_durable_work_folder(self):
        saved = Path(self.result["saved"])
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual(stata_run.durable_save_dir(self.built["survey"])
                         / assembly.DATA_NAME, saved)
        self.assertEqual(lf.THA_HARMONIZED, saved.parents[3].name)
        # CHANGED (2026-09-19, one folder for prep): the save folder is
        # Work/harmonization-prep/assembly.
        self.assertEqual(["Work", "harmonization-prep", "assembly"],
                         [saved.parents[2].name, saved.parents[1].name,
                          saved.parents[0].name])
        final = self.result["stata"]["final_run"]
        self.assertTrue(final["ok"], final)
        self.assertEqual(self.rows, assembly.run_counts(final, 1)["kept"])

    def test_the_saved_dataset_is_what_the_keep_rule_asked_for(self):
        frame, _ = key_tools._read_dta(Path(self.result["saved"]))
        self.assertEqual(self.rows, len(frame))
        self.assertEqual({"rows": len(frame), "columns": len(frame.columns)},
                         self.result["stata"]["final_run"]["final"])
        self.assertNotIn(lf.THA_NEW_CODE, set(frame["cwd"].astype(int)))
        self.assertTrue((frame["subnatid2_prev"].astype(int)
                         == frame["cwd"].astype(int)).all())
        self.assertNotIn("_merge", list(frame.columns))

    def test_python_wrote_no_dataset_and_stata_wrote_one(self):
        self.assertEqual([], self.built["trap"].calls)
        self.assertEqual({Path(self.result["saved"]).resolve()},
                         datasets_under(self.root)
                         - self.built["before_data"])

    def test_the_do_file_carries_the_counts_and_the_keep_rule(self):
        text = (self.built["out"] / assembly.DO_NAME).read_text()
        lines = text.splitlines()
        at = lines.index("keep if inlist(_merge, 1, 3)")
        self.assertEqual("drop _merge", lines[at + 1])
        for side in (1, 2, 3):
            self.assertIn(f'display "GLD_STEP 1 MERGE{side} "', text)
        self.assertEqual(stata_run.FINAL_SAVE, commands(text)[-1])


def commands(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("*")]


if __name__ == "__main__":
    unittest.main()
