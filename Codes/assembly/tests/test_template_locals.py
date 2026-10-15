"""assembly.do opens with the GLD template's sections 1.1 and 1.2.

The owner: "read the do file template, can we use the directories there,
like the locals there so whatever is used in the assembly do file, we're
consistent with the template ... the directory name is a local called
path in stata right? I think that is what we should use not raw".

Four groups hold the rule, each in both directions:

- THE TEMPLATE. On the THA fixture in the template's layout
  (server/country/level_1), assembly.do holds the template's section 1.1
  and 1.2 lines, with the template's local names in the template's order
  and the survey's real values. It has no "raw" and no "out" local, reads
  every raw file through path_in_stata, and saves in
  "`path_prep'/assembly". Section 1.3 uses only the template's locals and
  its own, so it pastes into a template do-file unchanged.
- THE FALLBACKS. For the pattern and for each layout that does not fit
  it, every path the locals produce is the real folder, in Python and,
  where Stata is installed, in Stata itself.
- THE GUARD. It reads path_in_stata and path_prep and refuses a do-file
  whose folders are not the survey's Data/Stata and durable
  Work/harmonization-prep, a drive alias of either included. The right
  do-file passes.
- REAL STATA (skipped where Stata is absent). The THA fixture runs end to
  end: the check run, the typed keep, the final run, and Stata saves
  Work/harmonization-prep/assembly/assembled.dta. A person's own run of
  assembly.do in batch Stata saves there too.

The template lines below are copied from the gld repository,
Support/C - Templates/GLD_Harmonization_Template.do on origin/main, so the
test needs no second repository.

No model and no network.
"""
from __future__ import annotations

import contextlib
import io
import re
import shutil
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

import pandas as pd  # noqa: E402

import assembly  # noqa: E402
import key_tools  # noqa: E402
import link_fixtures as lf  # noqa: E402
import prep_run  # noqa: E402
import prep_tools  # noqa: E402
import stata_exec  # noqa: E402
import stata_run  # noqa: E402
from survey_paths import find_stata_dir  # noqa: E402

STATA = stata_exec.find_stata_exe()


def _locals():
    """template_locals, imported when a test needs it.

    Imported inside the tests, so that on a checkout without the module
    each test fails on its own and the file still loads.
    """
    import template_locals  # noqa: PLC0415

    return template_locals
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")

# Section 1.1 of the template, line for line.
TEMPLATE_11 = [
    "*----------1.1: Initial commands------------------------------*",
    "",
    "clear",
    "set more off",
    "set mem 800m",
    "set varabbrev off",
]
# Section 1.2 of the template, line for line, with the six values of the
# first group left out: those are the survey's own.
TEMPLATE_12_HEAD = [
    "*----------1.2: Set directories------------------------------*",
    "",
    "* Define path sections",
]
TEMPLATE_12_REST = [
    "",
    "* From the definitions, set path chunks",
    'local level_1      "`country\'_`year\'_`survey\'"',
    'local level_2_mast "`level_1\'_`vermast\'_M"',
    'local level_2_harm "`level_1\'_`vermast\'_M_`veralt\'_A_GLD"',
    "",
    "* From chunks, define path_in, path_output folder",
    'local path_in_stata "`server\'/`country\'/`level_1\'/`level_2_mast\'/'
    'Data/Stata"',
    'local path_in_other "`server\'/`country\'/`level_1\'/`level_2_mast\'/'
    'Data/Original"',
    'local path_output   "`server\'/`country\'/`level_1\'/`level_2_harm\'/'
    'Data/Harmonized"',
    "",
    "* Define Output file name",
    'local out_file "`level_2_harm\'_ALL.dta"',
]
TEMPLATE_13 = "*----------1.3: Database assembly------------------------------*"
TEMPLATE_NAMES = ["server", "country", "year", "survey", "vermast", "veralt",
                  "level_1", "level_2_mast", "level_2_harm", "path_in_stata",
                  "path_in_other", "path_output", "out_file"]


def local_names(lines: list[str]) -> list[str]:
    return [match.group(1) for line in lines
            if (match := re.match(r"local (\w+)\s", line))]


def section(text: str, head: str, end: str) -> list[str]:
    lines = text.splitlines()
    return lines[lines.index(head):lines.index(end)]


def batch_stata(do_path: Path, cwd: Path) -> str:
    """Run one do-file in batch Stata, outside the guard. Returns the log."""
    cwd.mkdir(parents=True, exist_ok=True)
    subprocess.run([STATA, "-b", "do", str(do_path)], cwd=cwd,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=300, check=False)
    return (cwd / (do_path.stem + ".log")).read_text(errors="replace")


# ---------------------------------------------------------------------------
# the template
# ---------------------------------------------------------------------------


class TestAssemblyDoOpensWithTheTemplate(unittest.TestCase):
    """The THA fixture in the template's layout, after a prep run."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.survey = prep_run.build_survey(cls.root / "GLD")
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        cls.stata_dir = lf.tha_stata_dir(cls.survey)
        exe = prep_run.fake_stata(cls.root / "fake")
        cls.outcome = prep_run.run_prep(cls.survey, exe=exe)
        cls.text = (cls.prep_dir / assembly.DO_NAME).read_text()
        cls.lines = cls.text.splitlines()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_run_wrote_the_do_file(self):
        self.assertEqual(0, self.outcome["code"],
                         self.outcome["screen"][-2000:])

    def test_section_1_1_is_the_template_s_line_for_line(self):
        at = self.lines.index(TEMPLATE_11[0])
        self.assertEqual(TEMPLATE_11, self.lines[at:at + len(TEMPLATE_11)])
        # It opens the file: only the comment banner stands above it.
        self.assertTrue(all(line.startswith("*") or not line
                            for line in self.lines[:at]))

    def test_section_1_2_has_the_template_s_names_in_its_order(self):
        body = section(self.text, TEMPLATE_12_HEAD[0], TEMPLATE_13)
        self.assertEqual(TEMPLATE_NAMES, local_names(body))
        self.assertEqual(TEMPLATE_12_HEAD, body[:3])

    def test_the_chunks_and_the_folders_are_the_template_s_lines(self):
        body = section(self.text, TEMPLATE_12_HEAD[0], TEMPLATE_13)
        at = body.index("* From the definitions, set path chunks") - 1
        self.assertEqual(TEMPLATE_12_REST,
                         body[at:at + len(TEMPLATE_12_REST)])

    def test_the_values_are_the_survey_s_real_values(self):
        body = section(self.text, TEMPLATE_12_HEAD[0], TEMPLATE_13)
        self.assertEqual([
            f'local server  "{(self.root / "GLD").as_posix()}"',
            'local country "THA"', 'local year    "2004"',
            'local survey  "LFS"', 'local vermast "V01"',
            'local veralt  "V01"'], body[3:9])

    def test_there_is_no_raw_and_no_out_local(self):
        for name in ("raw", "out"):
            self.assertIsNone(re.search(rf"(?m)^\s*local\s+{name}\b",
                                        self.text), name)
            self.assertNotIn(f"`{name}'", self.text, name)

    def test_every_raw_file_is_read_through_path_in_stata(self):
        reads = re.findall(r'(?:use|using) "([^"]+)"', self.text)
        raw = [read for read in reads if not read.startswith("`using")]
        self.assertEqual(
            {f"`path_in_stata'/{lf.THA_MASTER_FILE}",
             f"`path_in_stata'/{lf.THA_CROSSWALK}"}, set(raw))

    def test_section_1_3_follows_and_the_save_names_path_prep(self):
        at = self.lines.index(TEMPLATE_13)
        self.assertLess(self.lines.index(TEMPLATE_11[0]), at)
        block = self.lines[at:]
        self.assertEqual(["path_prep"], local_names(block)[:1])
        self.assertEqual(stata_run.FINAL_SAVE,
                         [line for line in block if line.strip()][-1])
        self.assertEqual(
            ['capture mkdir "`server\'/`country\'/`level_1\'/'
             '`level_2_harm\'/Work"', *stata_run.mkdir_lines()],
            block[block.index(stata_run.FINAL_SAVE) - 3:
                  block.index(stata_run.FINAL_SAVE)])

    def test_section_1_3_uses_only_the_template_s_locals_and_its_own(self):
        """A harmonizer pastes section 1.3 into section 1.3 of a template
        do-file unchanged: every local it reads is a template local, one
        it defines itself, or a tempfile of its own."""
        block = "\n".join(self.lines[self.lines.index(TEMPLATE_13):])
        read = set(re.findall(r"`(\w+)'", block))
        own = set(local_names(block.splitlines())) | {"gld_rows"} | set(
            re.findall(r"tempfile (\w+)", block))
        self.assertEqual(set(), read - set(TEMPLATE_NAMES) - own)
        self.assertIn("path_in_stata", read)
        self.assertIn("path_prep", read)

    def test_every_path_the_locals_produce_is_the_real_folder(self):
        found, problem = _locals().folders(self.text)
        self.assertEqual("", problem)
        harmonized = self.survey / lf.THA_HARMONIZED
        self.assertEqual(self.stata_dir.as_posix(), found["path_in_stata"])
        self.assertEqual(self.prep_dir.as_posix(), found["path_prep"])
        self.assertEqual((self.stata_dir.parent / "Original").as_posix(),
                         found["path_in_other"])
        self.assertEqual((harmonized / "Data" / "Harmonized").as_posix(),
                         found["path_output"])
        self.assertEqual(f"{lf.THA_HARMONIZED}_ALL.dta", found["out_file"])


# ---------------------------------------------------------------------------
# the fallbacks
# ---------------------------------------------------------------------------


def make_layout(root: Path, kind: str) -> Path:
    """One survey on disk in the layout ``kind``. Returns the survey.

    Each layout holds one small dataset, so Stata can open it through
    path_in_stata.
    """
    if kind == "pattern":
        survey = root / "GLD" / "THA" / "THA_2004_LFS"
        stata = survey / "THA_2004_LFS_V01_M" / "Data" / "Stata"
        (survey / "THA_2004_LFS_V01_M_V02_A_GLD" / "Work").mkdir(parents=True)
    elif kind == "no_country_folder":
        survey = root / "surveys" / "THA_2004_LFS"
        stata = survey / "THA_2004_LFS_V01_M" / "Data" / "Stata"
        (survey / "THA_2004_LFS_V01_M_V01_A_GLD" / "Work").mkdir(parents=True)
    elif kind == "name_does_not_split":
        survey = root / "GLD" / "THA" / "THAILAND-LFS"
        stata = survey / "THAILAND-LFS_V01_M" / "Data" / "Stata"
        (survey / "THAILAND-LFS_V01_M_V01_A_GLD" / "Work").mkdir(parents=True)
    elif kind == "no_a_gld_folder":
        survey = root / "GLD" / "ASM" / "ASM_2026_LFS"
        stata = survey / "ASM_2026_LFS_V01_M" / "Data" / "Stata"
        (survey / "Work").mkdir(parents=True)
    elif kind == "no_master_folder":
        survey = root / "GLD" / "GEO" / "GEO_2024_LFS"
        stata = survey / "Data" / "Stata"
        (survey / "Work").mkdir(parents=True)
    else:
        raise ValueError(kind)
    stata.mkdir(parents=True)
    pd.DataFrame({"hhid": [1, 2], "age": [30, 40]}).to_stata(
        stata / "people.dta", write_index=False, version=118)
    return survey.resolve()


def real_folders(survey: Path) -> dict[str, str]:
    """The real folders of a survey, found the way the pipeline finds them.

    Data/Stata as find_stata_dir finds it, and Work as the guard finds it,
    which is run_readiness.find_work_folder's rule.
    """
    stata = find_stata_dir(survey)
    work = stata_exec._work_path(survey)
    return {"path_in_stata": stata.as_posix(),
            "path_in_other": (stata.parent / "Original").as_posix(),
            "path_prep": (work / "harmonization-prep").as_posix(),
            "work": work.as_posix(),
            "harmonized": work.parent.as_posix()}


LAYOUTS = ("pattern", "no_country_folder", "name_does_not_split",
           "no_a_gld_folder", "no_master_folder")
# The comment each layout must carry above a changed value, or None when
# the template's own lines give the real folders.
EXPECTED_NOTE = {
    "pattern": None,
    "no_country_folder": "The folder above this survey is not named THA, "
                         "so the paths leave the country folder out.",
    "name_does_not_split": "does not split into CCC_YYYY_SURV",
    "no_a_gld_folder": "has no _A_GLD folder yet",
    "no_master_folder": "path_in_stata is written in full",
}


class TestEveryPathIsTheRealFolder(unittest.TestCase):
    """The pattern and each layout that does not fit it."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.built = {}
        for kind in LAYOUTS:
            survey = make_layout(cls.root / kind, kind)
            real = real_folders(survey)
            section_lines, prep_lines, work = _locals().lines(
                real["path_in_stata"],
                stata_run.durable_save_dir(survey))
            cls.built[kind] = {"survey": survey, "real": real,
                               "section": section_lines,
                               "prep": prep_lines, "work": work}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_local_names_and_their_order_never_change(self):
        for kind, built in self.built.items():
            with self.subTest(kind=kind):
                self.assertEqual(TEMPLATE_NAMES, local_names(built["section"]))
                self.assertEqual(["path_prep"], local_names(built["prep"]))
                self.assertEqual(TEMPLATE_11,
                                 built["section"][:len(TEMPLATE_11)])

    def test_each_path_expands_to_the_real_folder(self):
        for kind, built in self.built.items():
            with self.subTest(kind=kind):
                found, problem = _locals().folders(
                    "\n".join(built["section"] + built["prep"]))
                self.assertEqual("", problem)
                real = built["real"]
                for name in ("path_in_stata", "path_in_other", "path_prep"):
                    self.assertEqual(real[name], found[name], name)
                self.assertEqual(real["work"], _locals().expand(
                    built["work"], found))

    def test_the_output_folder_is_the_harmonized_one_when_it_exists(self):
        for kind in ("pattern", "no_country_folder", "name_does_not_split"):
            with self.subTest(kind=kind):
                built = self.built[kind]
                found, _ = _locals().folders(
                    "\n".join(built["section"] + built["prep"]))
                self.assertEqual(built["real"]["harmonized"]
                                 + "/Data/Harmonized", found["path_output"])

    def test_the_pattern_uses_the_template_s_own_lines(self):
        built = self.built["pattern"]
        body = built["section"][len(TEMPLATE_11) + 1:]
        self.assertEqual(TEMPLATE_12_HEAD, body[:3])
        self.assertEqual(TEMPLATE_12_REST, body[9:])
        self.assertEqual('local veralt  "V02"', body[8])
        self.assertEqual([], [line for line in body[3:9]
                              if line.startswith("*")])

    def test_each_fallback_says_why_in_a_one_line_comment(self):
        for kind, note in EXPECTED_NOTE.items():
            with self.subTest(kind=kind):
                built = self.built[kind]
                comments = [line for line in built["section"]
                            + built["prep"] if line.startswith("* ")]
                if note is None:
                    self.assertFalse(any("because" in line or "sits above"
                                         in line or "has no" in line
                                         for line in comments), comments)
                else:
                    self.assertTrue(any(note in line for line in comments),
                                    comments)

    @needs_stata
    def test_stata_itself_reaches_the_real_folders(self):
        """Stata expands the same locals: it opens the dataset through
        path_in_stata and saves through path_prep, in every layout."""
        for kind, built in self.built.items():
            with self.subTest(kind=kind):
                real = built["real"]
                target = Path(real["path_prep"]) / "assembly" / "check.dta"
                do = self.root / f"{kind}.do"
                # Batch Stata wraps its log at 79 characters, and a long
                # path would wrap, so the line size is the widest one.
                do.write_text("\n".join([
                    "set linesize 255",
                    *built["section"], "", *built["prep"],
                    'use "`path_in_stata\'/people.dta", clear',
                    'display "GLD_OTHER `path_in_other\'"',
                    f'capture mkdir "{built["work"]}"',
                    *stata_run.mkdir_lines(),
                    'save "`path_prep\'/assembly/check.dta", replace',
                    ""]))
                log = batch_stata(do, self.root / f"cwd-{kind}")
                self.assertIsNone(re.search(r"(?m)^r\(\d+\);$", log), log)
                self.assertTrue(target.is_file(), log)
                self.assertIn(f"GLD_OTHER {real['path_in_other']}", log)


# ---------------------------------------------------------------------------
# the guard
# ---------------------------------------------------------------------------


class Keyboard:
    def __init__(self, answer: str = "yes"):
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(str(prompt))
        return self.answer


class TestTheGuardReadsTheNewLocals(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.survey = prep_run.build_survey(cls.root / "GLD")
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        cls.stata_dir = lf.tha_stata_dir(cls.survey)
        cls.exe = prep_run.fake_stata(cls.root / "fake")
        prep_run.run_prep(cls.survey, exe=cls.exe)
        cls.do_path = cls.prep_dir / assembly.DO_NAME
        cls.good = cls.do_path.read_text()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def setUp(self):
        self.do_path.write_text(self.good)

    def folders(self) -> dict:
        return {"stata_dir": self.stata_dir, "prep_dir": self.prep_dir}

    def with_line(self, name: str, value: str) -> str:
        line = next(one for one in self.good.splitlines()
                    if one.startswith(f"local {name} "))
        return self.good.replace(line, f'local {name} "{value}"')

    def run_tool(self, text: str) -> tuple[str, list]:
        """run_assembly_do on a do-file text. Returns the answer and the
        Stata logs that appeared in the scratch."""
        self.do_path.write_text(text)
        scratch = stata_exec.scratch_folder(self.survey)
        before = set(scratch.glob("*.log"))
        chat = prep_tools.PrepTools(self.survey, prep_dir=self.prep_dir)
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value=self.exe), \
                contextlib.redirect_stdout(io.StringIO()):
            answer = chat.run_assembly_do(confirm=Keyboard("yes"))
        return answer, sorted(set(scratch.glob("*.log")) - before)

    def test_the_right_do_file_passes_the_guard_and_runs(self):
        code, refusal = stata_run.code_to_run(self.good, **self.folders())
        self.assertEqual("", refusal)
        self.assertEqual([], stata_exec.lint(code))
        self.assertIn('use "`path_in_stata\'/lfs461.dta", clear', code)
        answer, logs = self.run_tool(self.good)
        self.assertIn("Stata ran assembly.do to the end", answer)
        self.assertEqual(1, len(logs))

    def test_path_in_stata_that_points_elsewhere_is_refused(self):
        other = self.root / "elsewhere" / "Data" / "Stata"
        other.mkdir(parents=True, exist_ok=True)
        text = self.with_line("path_in_stata", other.as_posix())
        _, refusal = stata_run.code_to_run(text, **self.folders())
        self.assertIn("its path_in_stata is", refusal)
        answer, logs = self.run_tool(text)
        self.assertIn("not this survey's Data/Stata folder", answer)
        self.assertIn("Nothing ran", answer)
        self.assertEqual([], logs)

    def test_path_prep_that_points_elsewhere_is_refused(self):
        other = self.root / "elsewhere" / "Work" / "harmonization-prep"
        other.mkdir(parents=True, exist_ok=True)
        text = self.with_line("path_prep", other.as_posix())
        _, refusal = stata_run.code_to_run(text, **self.folders())
        self.assertIn("its path_prep is", refusal)
        answer, logs = self.run_tool(text)
        self.assertIn("not this survey's durable Work/harmonization-prep "
                      "folder", answer)
        self.assertEqual([], logs)

    def test_a_drive_alias_of_either_folder_is_refused(self):
        """The alias names the same folder, and the guard still refuses
        it: the do-file must name the durable folder."""
        prep_alias = self.root / "X_PREP_ALIAS"
        stata_alias = self.root / "X_STATA_ALIAS"
        prep_alias.symlink_to(self.prep_dir, target_is_directory=True)
        stata_alias.symlink_to(self.stata_dir, target_is_directory=True)
        self.addCleanup(prep_alias.unlink)
        self.addCleanup(stata_alias.unlink)
        for name, alias, said in (
                ("path_prep", prep_alias, "its path_prep is"),
                ("path_in_stata", stata_alias, "its path_in_stata is")):
            with self.subTest(name=name):
                text = self.with_line(name, alias.as_posix())
                _, refusal = stata_run.code_to_run(text, **self.folders())
                self.assertIn(said, refusal)
                answer, logs = self.run_tool(text)
                self.assertIn("no longer matches the assembly plan", answer)
                self.assertEqual([], logs)

    def test_a_second_definition_is_refused(self):
        for extra in ('local path_in_stata "/elsewhere"',
                      'quietly local path_prep "/elsewhere"',
                      'loc path_prep "/elsewhere"'):
            with self.subTest(extra=extra):
                text = self.good.replace(
                    TEMPLATE_13, TEMPLATE_13 + "\n" + extra)
                _, refusal = stata_run.code_to_run(text, **self.folders())
                self.assertIn("more than once", refusal)
                answer, logs = self.run_tool(text)
                self.assertIn("more than once", answer)
                self.assertEqual([], logs)

    def test_the_old_raw_and_out_locals_are_refused(self):
        """A do-file written before 2026-09-19 names `raw' and `out'. The
        guard reads the template's locals, so it refuses the file and
        asks for a new one."""
        old = ('local raw "{0}"\nlocal out "{1}/assembly"\n'
               'use "`raw\'/lfs461.dta", clear\n'
               'save "`out\'/assembled.dta", replace\n').format(
            self.stata_dir.as_posix(), self.prep_dir.as_posix())
        _, refusal = stata_run.code_to_run(old, **self.folders())
        self.assertIn("does not define path_in_stata", refusal)
        answer, logs = self.run_tool(old)
        self.assertIn("write_assembly_do", answer)
        self.assertEqual([], logs)

    def test_a_work_line_that_names_another_folder_stays_and_is_refused(self):
        line = next(one for one in self.good.splitlines()
                    if one.startswith("capture mkdir") and "/Work" in one)
        text = self.good.replace(line, 'capture mkdir "/tmp/elsewhere"')
        code, refusal = stata_run.code_to_run(text, **self.folders())
        self.assertEqual("", code)
        self.assertIn("mkdir creates folders outside the scratch", refusal)


# ---------------------------------------------------------------------------
# real Stata
# ---------------------------------------------------------------------------


@needs_stata
class TestTheThaCaseInRealStataWithTheTemplate(unittest.TestCase):
    """harmonization-prep on the THA fixture with real Stata, then the
    person's own run of assembly.do in batch Stata."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.survey = prep_run.build_survey(cls.root / "GLD")
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        cls.saved = cls.prep_dir / "assembly" / assembly.DATA_NAME
        cls.rows = len(lf.tha_survey_frame())
        cls.outcome = prep_run.run_prep(cls.survey, exe=STATA,
                                        answers=("1 3",))
        cls.plan = (cls.prep_dir / assembly.JSON_NAME).read_text()
        cls.saved_by_prep = cls.saved.is_file()
        cls.frame_after_prep = (key_tools._read_dta(cls.saved)[0]
                                if cls.saved_by_prep else None)
        # The person's own run: the do-file in its place, with the
        # assembly folder gone.
        shutil.rmtree(cls.prep_dir / "assembly")
        cls.log_in_place = batch_stata(cls.prep_dir / assembly.DO_NAME,
                                       cls.root / "by-hand")
        cls.saved_in_place = cls.saved.is_file()
        # The same do-file copied out of the survey, with the whole Work
        # folder gone: Stata creates Work, harmonization-prep and assembly.
        copy = cls.root / "copied" / assembly.DO_NAME
        copy.parent.mkdir()
        shutil.copy(cls.prep_dir / assembly.DO_NAME, copy)
        shutil.rmtree(prep_run.work_folder(cls.survey))
        cls.log_no_work = batch_stata(copy, cls.root / "by-hand-2")
        cls.saved_no_work = cls.saved.is_file()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_check_run_the_typed_keep_and_the_final_run(self):
        self.assertEqual(0, self.outcome["code"],
                         self.outcome["screen"][-3000:])
        screen = self.outcome["screen"]
        self.assertEqual([], self.outcome["panels"])
        self.assertEqual(2, screen.count("Now running data assembly in Stata."))
        self.assertIn("as a check run", screen)
        self.assertIn("RUN the final assembly.do IN STATA and SAVE", screen)
        self.assertIn(", keep 1 3", screen)
        self.assertIn("_merge == 2:    1  row(s) of "
                      f"{lf.THA_CROSSWALK} with no match",
                      self.outcome["screen"])
        self.assertIn('"status": "assembled"', self.plan)

    def test_stata_saved_in_the_prep_folder(self):
        self.assertTrue(self.saved_by_prep)
        self.assertEqual(["Work", "harmonization-prep", "assembly"],
                         list(self.saved.parts[-4:-1]))
        self.assertEqual(self.rows, len(self.frame_after_prep))
        self.assertIn(f"saved: {self.saved}", self.outcome["screen"])

    def test_a_run_by_hand_saves_there_too(self):
        self.assertIsNone(re.search(r"(?m)^r\(\d+\);$", self.log_in_place),
                          self.log_in_place)
        self.assertIn(f"GLD_FINAL ROWS {self.rows} COLUMNS",
                      self.log_in_place)
        self.assertTrue(self.saved_in_place)

    def test_a_run_by_hand_creates_every_missing_level(self):
        self.assertIsNone(re.search(r"(?m)^r\(\d+\);$", self.log_no_work),
                          self.log_no_work)
        self.assertTrue(self.saved_no_work)


if __name__ == "__main__":
    unittest.main()
