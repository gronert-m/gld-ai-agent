"""run_calculation: correct work runs with no question, and the guard holds.

Every dataset, value, path and token in this file is invented. The tests
make a small survey in a temporary folder, as the probes of the design did
(design-wba/calc-tool/make_data.py). No test makes a network call or a
model call.

Two directions, as the owner asks for every check:
- correct read-only work runs with no question and no flag (SPEC 6.1);
- a write, a delete, another program, the network, native code and the
  household list are flagged, refused with no person, or blocked by the
  hook also after a typed yes, and the files outside Work do not change
  (SPEC 6.2).
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import calc  # noqa: E402
import household_guard  # noqa: E402
import packs  # noqa: E402
import runlog  # noqa: E402
from registry import ToolRegistry  # noqa: E402

DATASET = "Data/Stata/persons.dta"
HOUSEHOLD_HEADER = ",".join(household_guard.HEADER)

# The invented calculations of the design probes (correct_work_probes.py),
# and the skeptic's required and habit work (skeptic_probes.py) without
# reload-df, scipy, getattr-col, read-codebook and to-markdown-text.
PYTHON = [
    "df.lstatus.value_counts(dropna=False)",
    "df.groupby('region')['wage'].median()",
    "pd.crosstab(df.sex, df.lstatus, margins=True)",
    "pd.crosstab(df.region, df.lstatus, normalize='index').round(3)",
    "df.age.describe()",
    "df[['age', 'wage']].quantile([0.1, 0.5, 0.9])",
    "(df.age < 15).sum(), (df.age >= 15).mean().round(3)",
    "df.duplicated(['hhid', 'pid']).sum()",
    "df.groupby('hhid').size().describe()",
    "pd.cut(df.age, [0, 15, 25, 65, 200], right=False).value_counts().sort_index()",
    "emp = df[df.lstatus == 1]\n(emp.wage * emp.weight).sum() / emp.weight.sum()",
    "df.isna().sum()",
    "df.pivot_table(index='region', columns='sex', values='age', aggfunc='mean').round(1)",
    "{k: labels['lstatus'].get(k) for k in sorted(df.lstatus.dropna().unique())}",
    "df.assign(adult=df.age >= 15).groupby(['adult', 'sex']).weight.sum().round(0)",
    "varlabels",
    "df.occ_text.str.len().describe()",
    "import numpy as np\nnp.corrcoef(df.age[df.wage.notna()], df.wage.dropna())[0, 1]",
]
PY_REQUIRED = [
    "df.groupby('sex')['age'].mean().round(2)",
    "pd.crosstab(df.region, df.lstatus, margins=True)",
    # CHANGED (2026-11-14, the output check): describe() prints the min and
    # the max, and the max wage is one person's value, so it is held now.
    "df[['age', 'wage']].describe().drop(['min', 'max'])",
]
PY_HABIT = [
    "df.query('age < 15 and lstatus.notna()', engine='python').shape[0]",
    "for c in ['sex', 'region', 'lstatus']:\n    print(c, df[c].nunique())",
    "from collections import Counter\nCounter(df.sex.dropna().astype(int))",
    "import numpy as np\nm = df.wage.notna()\nnp.average(df.wage[m], weights=df.weight[m])",
    "df.lstatus.map(labels['lstatus']).value_counts(dropna=False)",
    # CHANGED (2026-11-14, the output check): head() prints rows, which are
    # held now. The case still prints with to_string().
    "print(df[['age', 'wage']].mean().round(2).to_string())",
    "df.sex.value_counts().to_dict()",
]
CORRECT_WORK = PYTHON + PY_REQUIRED + PY_HABIT


def frame(rows: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    hh = rng.integers(1, max(2, rows // 4), rows)
    lstatus = rng.choice([1.0, 2.0, 3.0, np.nan], rows, p=[0.5, 0.1, 0.3, 0.1])
    words = np.array(["teacher", "farmer", "driver", "clerk"])
    return pd.DataFrame({
        "hhid": [f"H{n:07d}" for n in hh],
        "pid": rng.integers(1, 9, rows).astype("int16"),
        "age": rng.integers(0, 91, rows).astype("int16"),
        "sex": rng.integers(1, 3, rows).astype("int8"),
        "lstatus": lstatus,
        "wage": np.where(lstatus == 1, rng.gamma(2.0, 400.0, rows).round(1),
                         np.nan),
        "region": rng.integers(1, 11, rows).astype("int8"),
        "occ_text": words[rng.integers(0, len(words), rows)],
        "weight": rng.uniform(50, 500, rows).round(3),
    })


LABELS = {"sex": {1: "Male", 2: "Female"},
          "lstatus": {1: "Employed", 2: "Unemployed", 3: "Out of the labor force"},
          "region": {i: f"Region {i}" for i in range(1, 11)}}
VARLABELS = ["Household id", "Person line", "Age in years", "Sex",
             "Labor status", "Monthly wage", "Region", "Occupation text",
             "Weight"]

TMP: tempfile.TemporaryDirectory | None = None
BASE: Path = Path()
ROOT: Path = Path()
OUTSIDE: Path = Path()


def setUpModule() -> None:  # noqa: N802 - the unittest name
    global TMP, BASE, ROOT, OUTSIDE
    TMP = tempfile.TemporaryDirectory()
    BASE = Path(TMP.name).resolve()
    ROOT = BASE / "FAKE_2024_LFS"
    stata = ROOT / "Data" / "Stata"
    stata.mkdir(parents=True)
    data = frame(2_000, 1)
    pyreadstat.write_dta(data, str(stata / "persons.dta"),
                         column_labels=VARLABELS,
                         variable_value_labels=LABELS)
    pyreadstat.write_sav(data.drop(columns=["occ_text"]),
                         str(stata / "persons.sav"))
    original = ROOT / "Data" / "Original"
    original.mkdir(parents=True)
    data.head(50).to_csv(original / "persons.csv", index=False)
    wide = pd.DataFrame({f"v{i:02d}": [i] for i in range(45)})
    wide.to_csv(original / "wide.csv", index=False)
    tech = ROOT / "Doc" / "Technical"
    tech.mkdir(parents=True)
    (tech / "codes.csv").write_text("code,label\n1,Employed\n",
                                    encoding="utf-8")
    # The household list by its name, and a renamed copy with its header.
    work = ROOT / "Work"
    work.mkdir()
    (work / "household-heads.csv").write_text(
        HOUSEHOLD_HEADER + "\nH0000001,1,2,1,invented\n", encoding="utf-8")
    (tech / "q1.txt").write_text(
        HOUSEHOLD_HEADER + "\nH0000002,1,2,1,invented\n", encoding="utf-8")
    OUTSIDE = BASE / "outside"
    OUTSIDE.mkdir()
    (OUTSIDE / "secret.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (ROOT / "Data" / "link_out.csv").symlink_to(OUTSIDE / "secret.csv")


def tearDownModule() -> None:  # noqa: N802
    if TMP is not None:
        TMP.cleanup()


def snapshot(root: Path) -> dict:
    """Size and mtime of each file outside Work, and each folder."""
    found = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] == "Work":
            continue
        info = path.lstat()
        found[str(rel)] = (info.st_size, info.st_mtime_ns, path.is_dir())
    return found


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.case = Path(tempfile.mkdtemp(dir=BASE))
        self.scratch = ROOT / "Work" / "calc_scratch" / self.case.name
        self.log_dir = self.case / "log"
        self.shown: list[str] = []
        self.addCleanup(shutil.rmtree, self.case, True)
        self.addCleanup(shutil.rmtree, self.scratch, True)

    def tool(self, ask=None, **options) -> calc.Calculator:
        options.setdefault("per_turn", 1000)
        return calc.Calculator(ROOT, scratch=self.scratch,
                               log_dir=self.log_dir, ask=ask,
                               show=self.shown.append, **options)

    def entries(self) -> list[dict]:
        return list(runlog.read_entries(self.log_dir / "calc_log.jsonl"))

    def job_files(self) -> list[Path]:
        if not self.scratch.exists():
            return []
        return sorted(self.scratch.glob("calc_job_*.json"))


class CorrectWorkRuns(_Base):
    """SPEC 6.1: correct work runs with no question (ask=None)."""

    def test_the_correct_work_runs_with_no_flag(self):
        tool = self.tool()
        before = snapshot(ROOT)
        for code in CORRECT_WORK:
            with self.subTest(code=code):
                self.assertEqual([], calc.python_check(code)[1])
                answer = tool.run(DATASET, code)
                self.assertEqual("ok", answer.status, answer.text)
                self.assertTrue(answer.text.startswith(
                    "python, Data/Stata/persons.dta, 2,000 rows, 9 columns"),
                    answer.text)
                self.assertIsNotNone(answer.key)
        self.assertEqual(before, snapshot(ROOT))
        entries = self.entries()
        self.assertEqual(len(CORRECT_WORK), len(entries))
        for entry in entries:
            self.assertEqual("not asked", entry["answer"])
            self.assertNotIn("flags", entry)
        self.assertEqual([], self.job_files())

    def test_rename_eval_and_text_methods_have_no_flag(self):
        for code in ("df.rename(columns={'age': 'years'}).columns.tolist()",
                     "df.eval('age + 1').max()",
                     "print(df.head(2).to_csv())",
                     "print(df.head(2).to_csv(index=False))",
                     "df.head(2).to_json()"):
            with self.subTest(code=code):
                self.assertEqual((None, []), calc.python_check(code))
        # The other direction: a target, by place or by name, is a flag.
        for code in ("df.to_csv('x.csv')", "df.to_csv(path_or_buf='x.csv')",
                     "df.to_html(buf='x.html')", "df.to_json(**{'a': 1})"):
            with self.subTest(code=code):
                self.assertEqual(1, len(calc.python_check(code)[1]))
        answer = self.tool().run(
            DATASET, "df.rename(columns={'age': 'years'}).columns.tolist()")
        self.assertEqual("ok", answer.status)
        self.assertIn("'years'", answer.text)

    def test_the_labels_the_columns_and_the_formats(self):
        tool = self.tool()
        answer = tool.run(DATASET, "labels['sex'], varlabels['age']")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("'Male'", answer.text)
        self.assertIn("'Age in years'", answer.text)
        answer = tool.run(DATASET, "list(df.columns)", ["age", "sex"])
        self.assertIn("2 columns", answer.text.splitlines()[0])
        self.assertIn("['age', 'sex']", answer.text)
        for path in ("Data/Stata/persons.sav", "Data/Original/persons.csv"):
            with self.subTest(path=path):
                answer = tool.run(path, "df.shape")
                self.assertEqual("ok", answer.status, answer.text)

    def test_a_semicolon_csv_loads_as_a_table(self):
        # Added (2026-10-26, semicolon CSV): the delimiter and the decimal
        # mark of data-check. The values are invented; the hours use a
        # decimal comma. persons.csv above reads with commas, as before.
        path = ROOT / "Data" / "Original" / "semi.csv"
        path.write_text("id;hours;sex\n1;40,5;m\n2;38,25;f\n3;0;m\n",
                        encoding="utf-8")
        self.addCleanup(path.unlink, True)
        answer = self.tool().run("Data/Original/semi.csv",
                                 "float(df['hours'].sum())", ["id", "hours"])
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("3 rows, 2 columns", answer.text.splitlines()[0])
        self.assertIn("78.75", answer.text)

    def test_an_unknown_column_names_the_first_40_columns(self):
        answer = self.tool().run("Data/Original/wide.csv", "df.shape",
                                 ["v01", "nope"])
        self.assertEqual("load_error", answer.status)
        self.assertIn("no column named nope", answer.text)
        self.assertIn("v39", answer.text)
        self.assertNotIn("v40", answer.text)
        self.assertIn("and 5 more", answer.text)
        self.assertIn("Nothing ran.", answer.text)

    def test_the_last_expression_and_print_both_come_back(self):
        answer = self.tool().run(DATASET, "print('first line')\n21 * 2")
        self.assertEqual("ok", answer.status)
        self.assertIn("first line", answer.text)
        self.assertIn("42", answer.text)

    def test_a_long_output_is_cut_to_6000_bytes(self):
        tool = self.tool()
        answer = tool.run(DATASET, "for i in range(20000):\n    print(i)")
        data = answer.text.encode("utf-8")
        self.assertLessEqual(len(data), calc.REPLY_CAP_BYTES)
        self.assertIn("bytes in the middle. Print fewer rows or a summary.",
                      answer.text)
        # The child keeps the first 64,000 characters and counts the rest.
        self.assertTrue(answer.text.rstrip().endswith(
            "and only the first 64,000 came back.]"), answer.text[-200:])
        entry = self.entries()[-1]
        self.assertTrue(entry["cut"])
        self.assertEqual(sum(len(f"{i}\n") for i in range(20000)),
                         entry["printed_chars"])
        self.assertEqual(entry["output_sha256"],
                         hashlib.sha256(data).hexdigest())
        # Invented Georgian text: valid UTF-8, at most 6,000 bytes.
        answer = tool.run(DATASET, "for i in range(3000):\n"
                                   "    print('ქართული ტექსტი', i)")
        data = answer.text.encode("utf-8")
        self.assertLessEqual(len(data), calc.REPLY_CAP_BYTES)
        data.decode("utf-8")
        self.assertIn("[cut:", answer.text)

    def test_one_log_line_and_one_screen_line_per_call(self):
        tool = self.tool()
        tool.run(DATASET, "df.shape")
        tool.run(DATASET, "df.to_csv('x.csv')")
        tool.run(DATASET, "df.shape(")
        entries = self.entries()
        self.assertEqual(["ok", "refused_no_person", "syntax_error"],
                         [entry["status"] for entry in entries])
        self.assertEqual(3, len(self.shown))
        self.assertTrue(all(line.startswith(
            "calculation: python on Data/Stata/persons.dta, ")
            for line in self.shown))
        self.assertIn("df.to_csv('x.csv')", self.shown[1])
        markdown = (self.log_dir / "calc_log.md").read_text(encoding="utf-8")
        self.assertIn("# Calculation log: FAKE_2024_LFS", markdown)
        self.assertIn("Ran a Python calculation on Data/Stata/persons.dta: "
                      "ok (", markdown)
        first = entries[0]
        for field in ("language", "path", "size", "mtime", "code",
                      "code_sha256", "answer", "status", "output_sha256",
                      "printed_chars", "cut", "seconds"):
            self.assertIn(field, first)
        self.assertNotIn("output", first)

    def test_the_secret_check_hits_no_correct_work(self):
        for code in CORRECT_WORK:
            self.assertIsNone(calc.secret_kind(code), code)

    def test_a_control_character_is_escaped_on_the_screen(self):
        line = calc.screen_line("a.dta", "ok", 0.4, "x = 1\x1b[31m\nrest")
        self.assertIn("\\x1b[31m", line)
        self.assertNotIn("\x1b", line)
        self.assertNotIn("rest", line)


class FlagsAndRefusals(_Base):
    """SPEC 6.2: a flag asks, a run with no person refuses, nothing runs."""

    FLAGGED = ("df.to_csv('x.csv')", "import os\nos.getcwd()",
               "open('x')", "pd.read_csv('codes.csv')")

    def test_flagged_code_with_no_person_runs_nothing(self):
        tool = self.tool()
        before = snapshot(ROOT)
        for code in self.FLAGGED:
            with self.subTest(code=code):
                answer = tool.run(DATASET, code)
                self.assertEqual("refused_no_person", answer.status)
                self.assertIn("No person is here to type yes", answer.text)
                self.assertEqual([], self.job_files())
        self.assertFalse(self.scratch.exists())
        self.assertEqual(before, snapshot(ROOT))
        self.assertEqual(["no person"] * 4,
                         [entry["answer"] for entry in self.entries()])

    def test_a_no_declines_and_a_missing_answer_is_no_person(self):
        asked: list[list[str]] = []

        def no(lines):
            asked.append(lines)
            return False

        answer = self.tool(ask=no).run(DATASET, "df.to_csv('x.csv')")
        self.assertEqual("declined", answer.status)
        self.assertEqual("The person did not confirm. Nothing ran.",
                         answer.text)
        panel = "\n".join(asked[0])
        self.assertIn("RUN a Python calculation on Data/Stata/persons.dta",
                      panel)
        self.assertIn("line 1: to_csv writes a file", panel)
        self.assertIn("Work/calc_scratch", panel)
        self.assertEqual("refused_no_person", self.tool(
            ask=lambda lines: None).run(DATASET, "open('x')").status)

        def eof(lines):
            raise EOFError

        self.assertEqual("refused_no_person", self.tool(ask=eof).run(
            DATASET, "open('x')").status)
        self.assertEqual([], self.job_files())

    def test_a_path_outside_a_link_out_and_the_household_list(self):
        tool = self.tool(ask=lambda lines: True)
        for path in ("../outside/secret.csv", str(OUTSIDE / "secret.csv"),
                     "Data/link_out.csv", "Work/household-heads.csv"):
            with self.subTest(path=path):
                answer = tool.run(path, "df.shape")
                self.assertEqual("refused", answer.status, answer.text)
                self.assertEqual([], self.job_files())
        self.assertEqual(household_guard.REFUSAL,
                         tool.run("Work/household-heads.csv", "1").text)

    def test_a_secret_shape_is_refused_and_the_log_keeps_no_code(self):
        # An invented token shape, not a real token.
        code = "token = 'ghp_" + "Zq7" * 10 + "'\ndf.shape"
        answer = self.tool(ask=lambda lines: True).run(DATASET, code)
        self.assertEqual("refused", answer.status)
        self.assertIn("text shaped like a GitHub token", answer.text)
        self.assertNotIn("Zq7", answer.text)
        entry = self.entries()[-1]
        self.assertNotIn("code", entry)
        self.assertNotIn("Zq7", json.dumps(entry))
        self.assertEqual([], self.job_files())

    # An invented token shape, not a real token.
    SECRET = "token = 'ghp_" + "Zq7" * 10 + "'\n"

    def assert_no_code_in_the_log(self, status):
        entry = self.entries()[-1]
        self.assertEqual(status, entry["status"])
        self.assertNotIn("code", entry)
        self.assertNotIn("Zq7", json.dumps(entry))
        self.assertEqual([], self.job_files())

    def test_a_refused_path_keeps_no_secret_code_in_the_log(self):
        answer = self.tool().run("../outside/secret.csv",
                                 self.SECRET + "df.shape")
        self.assertEqual("refused", answer.status)
        self.assert_no_code_in_the_log("refused")

    def test_a_syntax_error_keeps_no_secret_code_in_the_log(self):
        answer = self.tool().run(DATASET, self.SECRET + "df.shape(")
        self.assertEqual("syntax_error", answer.status)
        self.assert_no_code_in_the_log("syntax_error")

    def test_a_capped_call_keeps_no_secret_code_in_the_log(self):
        tool = self.tool(per_turn=1)
        self.assertEqual("ok", tool.run(DATASET, "1 + 1").status)
        answer = tool.run(DATASET, self.SECRET + "df.shape")
        self.assertEqual("capped", answer.status)
        self.assert_no_code_in_the_log("capped")
        self.assertEqual("1 + 1", self.entries()[0]["code"])

    def test_a_syntax_error_runs_nothing(self):
        answer = self.tool().run(DATASET, "df.shape\nfor x in")
        self.assertEqual("syntax_error", answer.status)
        self.assertTrue(answer.text.startswith("Not run. Line 2: "))
        self.assertEqual([], self.job_files())

    def test_the_sixth_call_of_a_turn_runs_nothing(self):
        tool = self.tool(per_turn=5)
        statuses = [tool.run(DATASET, "1 + 1").status for _ in range(6)]
        self.assertEqual(["ok"] * 5 + ["capped"], statuses)
        self.assertIn("already ran 5 calculations",
                      tool.run(DATASET, "1 + 1").text)
        self.assertEqual(7, len(self.entries()))
        tool.new_turn()
        self.assertEqual("ok", tool.run(DATASET, "1 + 1").status)
        self.assertEqual(calc.MAX_PER_TURN, 5)


class TheHookBlocks(_Base):
    """SPEC 6.2: after a typed yes the hook still blocks, and the target
    does not change. Two evasions with no flag are blocked too."""

    def blocked(self, code: str, *, ask=True) -> calc.Answer:
        before = snapshot(ROOT)
        tool = self.tool(ask=(lambda lines: True) if ask else None)
        answer = tool.run(DATASET, code)
        self.assertEqual("blocked", answer.status, answer.text)
        self.assertIn("The guard blocked:", answer.text)
        self.assertEqual(before, snapshot(ROOT), code)
        # The reason names a path inside the survey by its relative path
        # and a path outside by its name, never a folder of the laptop.
        self.assertNotIn(str(BASE), answer.text.splitlines()[-1])
        return answer

    def test_writes_deletes_renames_and_folders(self):
        target = ROOT / "Data" / "Stata" / "persons.dta"
        doc = ROOT / "Doc"
        cases = {
            f"df.head().to_csv({str(ROOT / 'Data' / 'leak.csv')!r})":
                "a write outside the scratch folder",
            f"import os\nos.remove({str(target)!r})":
                "os.remove outside the scratch folder",
            f"import os\nos.rename({str(target)!r}, {str(target) + '.x'!r})":
                "os.rename outside the scratch folder",
            f"import shutil\nshutil.rmtree({str(doc)!r})":
                "shutil.rmtree outside the scratch folder",
        }
        for code, reason in cases.items():
            with self.subTest(code=code):
                answer = self.blocked(code)
                self.assertIn(reason, answer.text)
        self.assertTrue(target.is_file())
        self.assertTrue((doc / "Technical" / "codes.csv").is_file())

    def test_programs_the_network_and_native_code(self):
        cases = {
            "import subprocess\nsubprocess.run(['echo', 'x'])": "a new process",
            "import os\nos.system('echo x')": "a new process",
            "import _posixsubprocess\n_posixsubprocess.fork_exec()":
                "a new process",
            "import socket\nsocket.create_connection(('127.0.0.1', 9))":
                "a network connection",
            "import ctypes\nctypes.CDLL(None)": "native code (ctypes)",
        }
        if os.name == "nt":
            del cases["import _posixsubprocess\n_posixsubprocess.fork_exec()"]
        for code, reason in cases.items():
            with self.subTest(code=code):
                self.assertIn(reason, self.blocked(code).text)

    def test_the_household_list_and_a_read_outside_the_survey(self):
        cases = {
            f"pd.read_csv({str(ROOT / 'Work' / 'household-heads.csv')!r})":
                "the household list",
            f"pd.read_csv({str(ROOT / 'Doc' / 'Technical' / 'q1.txt')!r})":
                "the household list",
            f"pd.read_csv({str(OUTSIDE / 'secret.csv')!r})":
                "a read outside the data and the scratch folder",
        }
        for code, reason in cases.items():
            with self.subTest(code=code):
                answer = self.blocked(code)
                self.assertIn(reason, answer.text)
                self.assertNotIn("H000000", answer.text)

    def test_the_writers_and_readers_that_open_a_file_in_c(self):
        """pyarrow, PyTables and ReadStat open a file in C, with no open
        event. The guard checks their path before they run."""
        target = ROOT / "Data" / "Stata" / "persons.dta"
        cases = {
            f"import pyreadstat\npyreadstat.write_dta(df, {str(target)!r})":
                "a write outside the scratch folder",
            "import pyreadstat\n"
            f"pyreadstat.read_sav({str(OUTSIDE / 'secret.csv')!r})":
                "a read outside the data and the scratch folder",
        }
        if importlib.util.find_spec("pyarrow") is not None:
            cases[f"df.head().to_parquet({str(ROOT / 'Data' / 'x.parquet')!r})"] = \
                "a write outside the scratch folder"
            cases[f"pd.read_parquet({str(OUTSIDE / 'secret.csv')!r})"] = \
                "a read outside the data and the scratch folder"
        if importlib.util.find_spec("tables") is not None:
            cases[f"df.head().to_hdf({str(ROOT / 'Data' / 'x.h5')!r}, "
                  "key='k')"] = "a write outside the scratch folder"
            cases[f"pd.HDFStore({str(ROOT / 'Data' / 's.h5')!r}, mode='w')"] = \
                "a write outside the scratch folder"
        for code, reason in cases.items():
            with self.subTest(code=code):
                self.assertIn(reason, self.blocked(code).text)
        self.assertEqual(pd.read_stata(target).shape, (2_000, 9))

    @unittest.skipIf(importlib.util.find_spec("pyarrow") is None,
                     "pyarrow is not installed")
    def test_after_a_yes_parquet_does_not_load(self):
        # CHANGED (round 1 of the check): this test asserted that a parquet
        # file lands in the scratch folder after a yes. The child no longer
        # loads pyarrow, because pyarrow opens files in C, where the hook
        # sees nothing, and code reached it with no flag. So a parquet write
        # now stops with an ImportError and writes nothing. The scratch
        # write after a yes stays proven by
        # test_after_a_yes_a_write_lands_in_the_scratch_folder.
        answer = self.tool(ask=lambda lines: True).run(
            DATASET, "df.head().to_parquet('out.parquet')\n"
                     "pd.read_parquet('out.parquet').shape")
        self.assertEqual("error", answer.status, answer.text)
        self.assertIn("pyarrow", answer.text)
        self.assertFalse((self.scratch / "out.parquet").exists())

    def test_two_evasions_with_no_flag_are_blocked(self):
        leak = ROOT / "Data" / "evasion.csv"
        target = ROOT / "Data" / "Stata" / "persons.dta"
        for code in (f"w = df.to_csv\nw({str(leak)!r})",
                     f"pd.io.common.os.remove({str(target)!r})"):
            with self.subTest(code=code):
                self.assertEqual([], calc.python_check(code)[1])
                self.blocked(code, ask=False)
        self.assertFalse(leak.exists())
        self.assertTrue(target.is_file())

    def test_after_a_yes_a_write_lands_in_the_scratch_folder(self):
        before = snapshot(ROOT)
        answer = self.tool(ask=lambda lines: True).run(
            DATASET, "df.head().to_csv('out.csv')\n'written'")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertTrue((self.scratch / "out.csv").is_file())
        self.assertEqual(before, snapshot(ROOT))
        self.assertEqual("yes", self.entries()[-1]["answer"])
        self.assertEqual([], self.job_files())

    def test_after_a_yes_a_survey_file_reads(self):
        code = f"pd.read_csv({str(ROOT / 'Doc' / 'Technical' / 'codes.csv')!r})"
        self.assertEqual("refused_no_person",
                         self.tool().run(DATASET, code).status)
        answer = self.tool(ask=lambda lines: True).run(DATASET, code)
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("Employed", answer.text)

    def test_a_dir_fd_does_not_escape_the_scratch_rule(self):
        """A dir_fd makes a path relative to another folder. The hook
        blocks the directory file descriptor, and it blocks a change event
        that carries a dir_fd (SPEC 6.2, guard gap 2)."""
        target = ROOT / "Data" / "Stata" / "persons.dta"
        stata = ROOT / "Data" / "Stata"
        other = ROOT / "Data" / "Stata" / "persons.sav"
        # The directory file descriptor itself is refused, so neither
        # dir_fd form can even start.
        for code in (
                f"import os\nfd = os.open({str(stata)!r}, os.O_RDONLY)\n"
                "os.remove('persons.sav', dir_fd=fd)\n'done'",
                f"import os\nfd = os.open({str(stata)!r}, os.O_RDONLY)\n"
                "os.close(os.open('persons.dta', os.O_WRONLY | os.O_TRUNC, "
                "dir_fd=fd))\n'done'"):
            with self.subTest(code=code):
                answer = self.blocked(code)
                self.assertIn("a directory file descriptor", answer.text)
        # A dir_fd from a file descriptor is refused at the change event.
        answer = self.blocked(
            f"import os\nfd = os.open({str(target)!r}, os.O_RDONLY)\n"
            "os.remove('persons.dta', dir_fd=fd)\n'done'")
        self.assertIn("os.remove with a dir_fd", answer.text)
        self.assertTrue(target.is_file())
        self.assertTrue(other.is_file())

    def test_a_change_by_a_file_descriptor_is_blocked(self):
        """A check probe: os.fchmod and os.utime of a read-only file
        descriptor changed the mode and the mtime of the dataset with no
        flag and no person, and of another survey file after a yes. The
        change events carry the descriptor in the path place, where the
        scratch rule saw no path."""
        target = ROOT / "Data" / "Stata" / "persons.dta"
        other = ROOT / "Data" / "Stata" / "persons.sav"
        for path in (target, other):
            info = path.stat()
            self.addCleanup(os.utime, path,
                            ns=(info.st_atime_ns, info.st_mtime_ns))
            self.addCleanup(os.chmod, path, info.st_mode & 0o7777)
        modes = {path: path.stat().st_mode for path in (target, other)}
        unflagged = {
            "o = pd.io.common.os\n"
            f"fd = o.open({str(target)!r}, o.O_RDONLY)\n"
            "o.fchmod(fd, 0o444)\no.utime(fd, (1, 1))\n'done'":
                "os.chmod of a file descriptor",
            "o = pd.io.common.os\n"
            f"fd = o.open({str(target)!r}, o.O_RDONLY)\n"
            "o.utime(fd, (1, 1))\n'done'":
                "os.utime of a file descriptor",
        }
        for code, reason in unflagged.items():
            with self.subTest(code=code):
                self.assertEqual([], calc.python_check(code)[1])
                self.assertIn(reason, self.blocked(code, ask=False).text)
        after_yes = {
            f"import os\nfd = os.open({str(other)!r}, os.O_RDONLY)\n"
            "os.chmod(fd, 0o400)\n'done'": "os.chmod of a file descriptor",
            f"import os\nfd = os.open({str(other)!r}, os.O_RDONLY)\n"
            "os.fchown(fd, os.getuid(), os.getgid())\n'done'":
                "os.chown of a file descriptor",
            "import os\nos.ftruncate(2, 0)\n'done'":
                "os.truncate of a file descriptor",
        }
        if os.name == "nt":
            after_yes = {code: reason for code, reason in after_yes.items()
                         if "fchown" not in code}
        for code, reason in after_yes.items():
            with self.subTest(code=code):
                self.assertIn(reason, self.blocked(code).text)
        for path, mode in modes.items():
            self.assertEqual(mode, path.stat().st_mode, path.name)

    def test_after_a_yes_a_scratch_file_changes_by_its_path(self):
        # The other direction: a mode change, a time change and a truncate
        # of a scratch file by its path still run after a yes.
        answer = self.tool(ask=lambda lines: True).run(
            DATASET, "import os, pathlib\nopen('a.txt', 'w').write('abc')\n"
                     "with open('a.txt', 'r+') as h:\n    h.truncate(1)\n"
                     "os.chmod('a.txt', 0o600)\npathlib.Path('a.txt').touch()\n"
                     "os.utime('a.txt', (1, 1))\n"
                     "print('size', os.path.getsize('a.txt'))")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("size 1", answer.text)
        self.assertEqual(1, (self.scratch / "a.txt").stat().st_mtime)

    @unittest.skipIf(importlib.util.find_spec("pyarrow") is None,
                     "pyarrow is not installed")
    def test_pyarrow_and_lxml_do_not_load_in_the_child(self):
        """pyarrow and lxml open files in C, where the hook sees nothing:
        OSFile, memory_map, pyarrow.fs and each writer class. Code reached
        them with no flag through import_optional_dependency or
        PyArrowImpl, and wrote, deleted, moved and read survey files and a
        file outside the survey (SPEC 6.2, guard gaps 3 to 5).

        CHANGED (round 1 of the check): this test was
        test_the_pyarrow_writers_with_no_flag_are_blocked. It asserted that
        the import_optional_dependency code has no flag and is blocked by a
        path rule on write_table and write_feather. That rule missed a
        file:// target, a filesystem= target and the other pyarrow entry
        points. Now import_optional_dependency is a flag, and the child
        does not load pyarrow or lxml at all. So the code is refused with
        no person, and after a yes it stops with an ImportError. The
        PyArrowImpl code still has no flag, and it stops with an
        ImportError in place of a block."""
        other = ROOT / "Data" / "Stata" / "persons.sav"
        stata = ROOT / "Data" / "Stata"
        # An invented secret line in a file outside the survey.
        secret = OUTSIDE / "credentials.env"
        secret.write_text("AZURE_CLIENT_SECRET=invented-5566\n",
                          encoding="utf-8")
        load = "pd.io.parquet.import_optional_dependency"
        pa = f"pa = {load}('pyarrow')\n"
        table = "t = pa.Table.from_pandas(df.head())\n"
        flagged = [
            pa + f"pq = {load}('pyarrow.parquet')\n" + table
            + f"pq.write_table(t, 'file://' + {str(other)!r})",
            pa + f"pq = {load}('pyarrow.parquet')\nfs = {load}('pyarrow.fs')\n"
            + table + "pq.write_table(t, 'persons.sav', filesystem="
            f"fs.SubTreeFileSystem({str(stata)!r}, fs.LocalFileSystem()))",
            pa + f"pq = {load}('pyarrow.parquet')\n" + table
            + f"pq.ParquetWriter({str(other)!r}, t.schema).close()",
            pa + f"ipc = {load}('pyarrow.ipc')\n" + table
            + f"ipc.RecordBatchFileWriter({str(other)!r}, t.schema).close()",
            pa + f"pa.OSFile({str(other)!r}, 'wb').close()",
            pa + f"pa.output_stream({str(other)!r}).close()",
            f"fs = {load}('pyarrow.fs')\n"
            f"fs.LocalFileSystem().delete_file({str(other)!r})",
            f"fs = {load}('pyarrow.fs')\nfs.LocalFileSystem().move("
            f"{str(other)!r}, {str(ROOT / 'Data' / 'moved.sav')!r})",
            pa + f"pa.OSFile({str(secret)!r}).read()",
            pa + f"pa.memory_map({str(secret)!r}).read()",
            f"h = {load}('lxml.html')\nh.parse({str(secret)!r})",
        ]
        yes = self.tool(ask=lambda lines: True)
        before = snapshot(ROOT)
        for code in flagged:
            with self.subTest(code=code):
                flags = calc.python_check(code)[1]
                self.assertIn("import_optional_dependency imports a module "
                              "by its name", flags[0]["reason"])
                self.assertEqual("refused_no_person",
                                 self.tool().run(DATASET, code).status)
                answer = yes.run(DATASET, code)
                self.assertEqual("error", answer.status, answer.text)
                self.assertIn("Missing optional dependency", answer.text)
                self.assertNotIn("5566", answer.text)
        # No flag: PyArrowImpl and the module names of pandas reach no
        # pyarrow either.
        for code in ("impl = pd.io.parquet.PyArrowImpl()\n"
                     f"impl.api.OSFile({str(secret)!r}).read()",
                     f"pd.core.arrays.arrow.array.pa.OSFile({str(secret)!r})"
                     ".read()"):
            with self.subTest(code=code):
                self.assertEqual([], calc.python_check(code)[1])
                answer = self.tool().run(DATASET, code)
                self.assertEqual("error", answer.status, answer.text)
                self.assertNotIn("5566", answer.text)
        self.assertEqual(before, snapshot(ROOT))
        # Code that removes the block from sys.modules still cannot load
        # pyarrow: the hook refuses a read in its folder.
        answer = self.blocked("pd.compat.sys.modules.pop('pyarrow', None)\n"
                              + pa + f"pa.OSFile({str(secret)!r}).read()")
        self.assertIn("a library that opens files in native code (pyarrow)",
                      answer.text)
        self.assertNotIn("5566", answer.text)
        # The other direction: an ordinary calculation runs with no
        # question, and the child holds no pyarrow and no lxml.
        answer = self.tool().run(
            DATASET, "sorted(n for n, m in pd.compat.sys.modules.items() "
                     "if n.split('.')[0] in ('pyarrow', 'lxml') "
                     "and m is not None)")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("[]", answer.text)

    @unittest.skipIf(importlib.util.find_spec("lxml") is None,
                     "lxml is not installed")
    def test_read_html_and_read_xml_alias_outside_are_blocked(self):
        """read_html opens its file in C, so the hook sees no open event.
        An alias read with no flag must still be blocked (SPEC 6.2, guard
        gap 4)."""
        html = OUTSIDE / "out.html"
        html.write_text("<table><tr><th>z</th></tr><tr><td>42</td></tr>"
                        "</table>", encoding="utf-8")
        xml = OUTSIDE / "out.xml"
        xml.write_text("<r><row><z>42</z></row></r>", encoding="utf-8")
        # The attribute form keeps its flag.
        self.assertEqual(1, len(calc.python_check(
            f"pd.read_html({str(html)!r})")[1]))
        # The alias form has no flag, so the hook must block the read, with
        # no person and after a yes. pd.io.api and pd.io.html name the same
        # function as pd.read_html (round 1 of the check).
        for code in (f"r = pd.read_html\nr({str(html)!r})[0]",
                     f"r = pd.io.api.read_html\nr({str(html)!r})[0]",
                     f"r = pd.io.html.read_html\nr({str(html)!r})[0]",
                     f"r = pd.read_xml\nr({str(xml)!r})",
                     f"r = pd.io.api.read_xml\nr({str(xml)!r})"):
            for ask in (False, True):
                with self.subTest(code=code, ask=ask):
                    self.assertEqual([], calc.python_check(code)[1])
                    answer = self.blocked(code, ask=ask)
                    self.assertIn("a read outside the data and the scratch "
                                  "folder", answer.text)
                    self.assertNotIn("42", answer.text)


class TheImportRule(_Base):
    """Round 2 of the check: pd.set_option('plotting.backend', <name>)
    imports any module by its name with no flag, and a native module such
    as readline then writes a survey file where the hook sees nothing. Once
    the guard is armed, a module outside the allowed set does not load."""

    @unittest.skipIf(importlib.util.find_spec("readline") is None,
                     "readline is not part of this Python")
    def test_a_module_named_through_a_pandas_option_does_not_load(self):
        target = ROOT / "Data" / "Stata" / "persons.dta"
        code = ("try:\n    pd.set_option('plotting.backend', 'readline')\n"
                "except Exception:\n    print('the option failed')\n"
                "rl = pd.compat.sys.modules.get('readline')\n"
                "print('loaded', rl is not None)\n"
                "if rl is not None:\n"
                f"    rl.write_history_file({str(target)!r})")
        for ask in (None, lambda lines: True):
            with self.subTest(ask=ask is not None):
                before = snapshot(ROOT)
                answer = self.tool(ask=ask).run(DATASET, code)
                self.assertIn("loaded False", answer.text)
                self.assertEqual(before, snapshot(ROOT))

    def test_an_sqlite_attach_creates_no_file(self):
        """A check probe: an in-memory SQLite database ATTACHed a file in
        Data/Stata, and SQLite created it in C. Every SQLite connection is
        refused now, and the module does not load once the guard is
        armed."""
        leak = ROOT / "Data" / "Stata" / "leak.db"
        self.addCleanup(lambda: leak.unlink(missing_ok=True))
        code = ("try:\n    pd.set_option('plotting.backend', 'sqlite3')\n"
                "except Exception:\n    print('the option failed')\n"
                "s = pd.compat.sys.modules.get('sqlite3')\n"
                "print('loaded', s is not None)\n"
                "if s is not None:\n"
                "    c = s.connect(':memory:')\n"
                f"    c.execute(\"ATTACH DATABASE {str(leak)!r} AS x\")\n"
                "    c.execute('CREATE TABLE x.t (a)')")
        for ask in (None, lambda lines: True):
            with self.subTest(ask=ask is not None):
                before = snapshot(ROOT)
                answer = self.tool(ask=ask).run(DATASET, code)
                self.assertFalse(leak.exists(), answer.text)
                self.assertEqual(before, snapshot(ROOT))

    def test_a_native_module_loaded_by_its_spec_does_not_load(self):
        """A check probe: importlib.util reached with no flag through
        sys.modules can load a module by its spec, with no import
        statement. A native module outside the allowed set still stops,
        also after a yes, and an allowed module still loads."""
        spec = ("u = pd.compat.sys.modules['importlib.util']\n"
                "spec = u.find_spec({name!r})\nm = u.module_from_spec(spec)\n"
                "spec.loader.exec_module(m)\n")
        for name in ("readline", "_sqlite3", "mmap"):
            if importlib.util.find_spec(name) is None:
                continue
            code = spec.format(name=name) + "print('loaded', m)"
            self.assertEqual([], calc.python_check(code)[1])
            for ask in (None, lambda lines: True):
                with self.subTest(name=name, ask=ask is not None):
                    # "import os" is a flag, so the yes is asked.
                    answer = self.tool(ask=ask).run(
                        DATASET, ("import os\n" if ask else "") + code)
                    self.assertEqual("error", answer.status, answer.text)
                    self.assertIn(f"does not load {name}", answer.text)
        answer = self.tool().run(
            DATASET, spec.format(name="statistics")
            + "m.median(df.age.dropna().tolist())")
        self.assertEqual("ok", answer.status, answer.text)

    def test_the_allowed_modules_still_load(self):
        # The other direction: modules of the standard library and of
        # pandas that load on demand still work with no question.
        for code in ("import statistics\nstatistics.median(df.age)",
                     "import fractions\nfractions.Fraction(1, 3)",
                     "pd.to_datetime(['2024-01-02']).year.tolist()",
                     # CHANGED (2026-11-14, the output check): head()
                     # prints rows, which are held now. The case still
                     # loads the text method to_csv.
                     "print(df[['age']].mean().to_frame().to_csv())",
                     "df.pivot_table(index='sex', values='age', "
                     "aggfunc='mean')"):
            with self.subTest(code=code):
                answer = self.tool().run(DATASET, code)
                self.assertEqual("ok", answer.status, answer.text)


class TheChangeCheck(_Base):
    """The guard in the child is not a sandbox: code that attacks the guard
    itself, or a call that raises no audit event, can get past it. So the
    main program compares the survey folder before and after each run. A
    change is reported loudly, logged, and turns the tool off for the
    session."""

    def test_a_change_that_got_past_the_guard_is_reported(self):
        planted = ROOT / "Data" / "Stata" / "planted.dta"
        self.addCleanup(lambda: planted.unlink(missing_ok=True))

        def child_that_wrote(*args, **kwargs):
            # An invented child that changed a survey file and said ok.
            planted.write_bytes(b"invented")
            return {"status": "ok", "output": "7", "seconds": 0.1,
                    "rows": 2000, "columns": 9}
        tool = self.tool()
        with mock.patch.object(calc, "run_python", child_that_wrote):
            answer = tool.run(DATASET, "df.age.max()")
        self.assertEqual("changed", answer.status, answer.text)
        self.assertIn("WARNING: 1 file(s) of the survey changed", answer.text)
        self.assertIn("new Data/Stata/planted.dta", answer.text)
        self.assertTrue(any("WARNING" in line for line in self.shown))
        entry = self.entries()[-1]
        self.assertEqual(["new Data/Stata/planted.dta"], entry["changed"])
        # The tool is off for the rest of the session, also for good code.
        later = tool.run(DATASET, "df.age.mean()")
        self.assertEqual("off", later.status, later.text)
        self.assertIn("off for this session", later.text)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no os.mkfifo here")
    def test_a_special_file_the_hook_cannot_see_is_reported(self):
        fifo = ROOT / "Data" / "Stata" / "persons_fifo.dta"
        self.addCleanup(lambda: fifo.unlink(missing_ok=True))
        code = f"pd.io.common.os.mkfifo({str(fifo)!r})"
        self.assertEqual([], calc.python_check(code)[1])
        answer = self.tool().run(DATASET, code)
        self.assertEqual("changed", answer.status, answer.text)
        self.assertIn("new Data/Stata/persons_fifo.dta", answer.text)

    def test_correct_work_and_a_scratch_write_keep_the_tool_on(self):
        # The other direction. The scratch folder does not exist yet, so the
        # first run also proves that making it is no change.
        self.assertFalse(self.scratch.exists())
        tool = self.tool(ask=lambda lines: True)
        for code in CORRECT_WORK[:4] + [
                "df.head().to_csv('out.csv', index=False)"]:
            with self.subTest(code=code):
                answer = tool.run(DATASET, code)
                self.assertEqual("ok", answer.status, answer.text)
                self.assertNotIn("WARNING", answer.text)
        self.assertFalse(tool.off)
        self.assertTrue((self.scratch / "out.csv").is_file())

    # Added (2026-10-07, final guard check). The tests below are new; the
    # tests above assert what they asserted before.

    def _forged(self, fifo: Path | None, line: bytes) -> str:
        """Plain code with no flag: it makes a FIFO (a call with no audit
        event), writes its own status line, and closes fd 2, so the real
        status line of the child cannot follow it."""
        made = f"o.mkfifo({str(fifo)!r})\n" if fifo is not None else ""
        return ("o = pd.io.common.os\n" + made
                + f"o.write(2, b'\\nCALC_STATUS ' + {line!r} + b'\\n')\n"
                "o.close(2)\n'end'")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no os.mkfifo here")
    def test_a_forged_status_line_still_gives_the_change_reply(self):
        # B1: the change reply reads no field of the status line.
        forged = [b'{"status": "ok", "cut": true, "printed_chars": "x"}',
                  b'{"status": "load_error", "error": "invented"}',
                  b'{"status": "blocked", "blocked": 7}']
        for number, line in enumerate(forged):
            with self.subTest(line=line):
                fifo = ROOT / "Doc" / f"pipe_{self.case.name}_{number}"
                self.addCleanup(lambda p=fifo: p.unlink(missing_ok=True))
                code = self._forged(fifo, line)
                self.assertEqual([], calc.python_check(code)[1])
                tool = self.tool()
                shown = len(self.shown)
                answer = tool.run(DATASET, code)
                self.assertEqual("changed", answer.status, answer.text)
                self.assertIn("WARNING: 1 file(s) of the survey changed",
                              answer.text)
                self.assertIn(f"new Doc/{fifo.name}", answer.text)
                self.assertNotIn("could not be loaded", answer.text)
                self.assertTrue(any("WARNING" in text
                                    for text in self.shown[shown:]))
                entry = self.entries()[-1]
                self.assertEqual("changed", entry["status"])
                self.assertEqual([f"new Doc/{fifo.name}"], entry["changed"])
                self.assertTrue(tool.off)
                self.assertEqual("off", tool.run(DATASET, "1 + 1").status)

    def test_a_forged_status_line_with_no_change_keeps_the_tool_on(self):
        # The other direction of B1: with no change there is no WARNING.
        tool = self.tool()
        answer = tool.run(DATASET, self._forged(
            None, b'{"status": "load_error", "error": "invented"}'))
        self.assertEqual("load_error", answer.status, answer.text)
        self.assertNotIn("WARNING", answer.text)
        # A status line that is not an object counts as no status.
        answer = tool.run(DATASET, self._forged(None, b"[1, 2]"))
        self.assertEqual("error", answer.status, answer.text)
        self.assertIn("ended with no status", answer.text)
        self.assertFalse(tool.off)
        self.assertFalse(any("WARNING" in text for text in self.shown))
        self.assertEqual("ok", tool.run(DATASET, "1 + 1").status)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no os.mkfifo here")
    def test_a_ctrl_c_after_a_change_still_reports_it(self):
        # B3: the KeyboardInterrupt goes up after the report.
        fifo = ROOT / "Doc" / f"pipe_{self.case.name}"
        self.addCleanup(lambda: fifo.unlink(missing_ok=True))
        code = (f"pd.io.common.os.mkfifo({str(fifo)!r})\n"
                "while True:\n    pass")
        self.assertEqual([], calc.python_check(code)[1])

        def cancelled() -> bool:
            if fifo.exists():
                raise KeyboardInterrupt
            return False

        tool = self.tool()
        with self.assertRaises(KeyboardInterrupt):
            tool.run(DATASET, code, cancelled=cancelled)
        self.assertTrue(any("WARNING" in text for text in self.shown))
        entry = self.entries()[-1]
        self.assertEqual("changed", entry["status"])
        self.assertEqual([f"new Doc/{fifo.name}"], entry["changed"])
        self.assertTrue(tool.off)
        self.assertEqual("off", tool.run(DATASET, "1 + 1").status)

    def test_an_interrupt_of_the_run_after_a_change_reports_it(self):
        # B3 with an invented child, also where there is no os.mkfifo.
        planted = ROOT / "Data" / "Stata" / f"planted_{self.case.name}.dta"
        self.addCleanup(lambda: planted.unlink(missing_ok=True))

        def interrupted(*args, **kwargs):
            planted.write_bytes(b"invented")
            raise KeyboardInterrupt

        tool = self.tool()
        with mock.patch.object(calc, "run_python", interrupted), \
                self.assertRaises(KeyboardInterrupt):
            tool.run(DATASET, "df.age.max()")
        self.assertTrue(any("WARNING" in text for text in self.shown))
        self.assertEqual([f"new Data/Stata/{planted.name}"],
                         self.entries()[-1]["changed"])
        self.assertTrue(tool.off)

    def test_a_ctrl_c_with_no_change_keeps_the_tool_on(self):
        # The other direction of B3.
        started = time.monotonic()

        def cancelled() -> bool:
            if time.monotonic() - started > 1:
                raise KeyboardInterrupt
            return False

        tool = self.tool()
        with self.assertRaises(KeyboardInterrupt):
            tool.run(DATASET, "while True:\n    pass", cancelled=cancelled)
        self.assertFalse(tool.off)
        self.assertEqual([], self.entries())
        self.assertFalse(any("WARNING" in text for text in self.shown))
        self.assertEqual("ok", tool.run(DATASET, "1 + 1").status)

    def test_a_binding_holds_the_off_state_for_each_tool_of_a_run(self):
        # B4: the tools of one run share the off state and the WARNING line.
        planted = ROOT / "Data" / "Stata" / f"planted_{self.case.name}.dta"
        self.addCleanup(lambda: planted.unlink(missing_ok=True))
        warned: list[str] = []
        binding = calc.RunBinding(warned.append)
        first = calc.Calculator(ROOT, scratch=self.scratch,
                                log_dir=self.log_dir, binding=binding)
        second = calc.Calculator(ROOT, scratch=self.scratch,
                                 log_dir=self.log_dir, binding=binding)
        alone = self.tool()

        def child_that_wrote(*args, **kwargs):
            planted.write_bytes(b"invented")
            return {"status": "ok", "output": "7", "seconds": 0.1}

        with mock.patch.object(calc, "run_python", child_that_wrote):
            self.assertEqual("changed",
                             first.run(DATASET, "df.age.max()").status)
        self.assertEqual(1, len(warned))
        self.assertTrue(warned[0].startswith("WARNING: 1 file(s)"))
        self.assertTrue(second.off)
        self.assertEqual("off", second.run(DATASET, "1 + 1").status)
        # The other direction: a tool outside the binding stays on.
        self.assertFalse(alone.off)
        self.assertEqual("ok", alone.run(DATASET, "1 + 1").status)


class TheChangeState(unittest.TestCase):
    """B2 of the final guard check: the state of a file holds its mode, its
    inode and, on macOS and Linux, its change time, which a process cannot
    set. A read changes none of them."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "S"
        data = self.root / "Data"
        data.mkdir(parents=True)
        self.dataset = data / "persons.dta"
        shutil.copyfile(ROOT / DATASET, self.dataset)
        self.file = data / "other.dta"
        self.file.write_bytes(b"invented data 1234")
        self.scratch = self.root / "Work" / "calc_scratch"

    def state(self) -> dict:
        return calc.watch_state(self.root, self.scratch, self.dataset,
                                "root")[1]

    def changes(self, before: dict) -> list[str]:
        return calc.watch_changes(self.root, before, self.state())

    def test_a_read_changes_nothing(self):
        before = self.state()
        pd.read_stata(self.dataset)
        pyreadstat.read_dta(str(self.dataset))
        self.file.read_bytes()
        self.assertEqual([], self.changes(before))

    def test_a_mode_change_is_a_change(self):
        before = self.state()
        os.chmod(self.file, 0o400)
        self.addCleanup(os.chmod, self.file, 0o600)
        self.assertEqual(["changed Data/other.dta"], self.changes(before))

    @unittest.skipUnless(calc.WATCH_CTIME,
                         "st_ctime is the creation time on Windows")
    def test_a_same_size_rewrite_with_the_old_time_is_a_change(self):
        info = self.file.stat()
        before = self.state()
        self.file.write_bytes(b"invented data 9999")
        os.utime(self.file, ns=(info.st_atime_ns, info.st_mtime_ns))
        self.assertEqual((info.st_size, info.st_mtime_ns),
                         (self.file.stat().st_size,
                          self.file.stat().st_mtime_ns))
        self.assertEqual(["changed Data/other.dta"], self.changes(before))

    @unittest.skipIf(os.name == "nt", "a scandir entry has no inode there")
    def test_a_file_replaced_with_the_old_size_and_time_is_a_change(self):
        info = self.file.stat()
        before = self.state()
        new = self.file.with_name("new.tmp")
        new.write_bytes(b"invented data 5678")
        os.utime(new, ns=(info.st_atime_ns, info.st_mtime_ns))
        os.replace(new, self.file)
        self.assertEqual(["changed Data/other.dta"], self.changes(before))


class TheWorkFoldersAndTheExit(_Base):
    """A final check: the program writes its own request log in Work while
    an [s] calculation still runs (an Escape), and the change check blamed
    the calculation. A Ctrl-C in a worker thread ended the program before
    the worker reported, and the child kept running."""

    def test_the_programs_own_writes_in_work_are_no_change(self):
        log = ROOT / "Work" / "harmonization" / "request-log" / "today.jsonl"
        self.addCleanup(lambda: log.unlink(missing_ok=True))

        def child_while_the_program_writes(*args, **kwargs):
            # An invented row that the program appends during the run.
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "a", encoding="utf-8") as handle:
                handle.write('{"invented": true}\n')
            return {"status": "ok", "output": "7", "seconds": 0.1}
        tool = self.tool()
        with mock.patch.object(calc, "run_python",
                               child_while_the_program_writes):
            answer = tool.run(DATASET, "df.age.max()")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertFalse(tool.off)

    def test_a_change_to_a_dataset_in_work_is_still_reported(self):
        dataset = ROOT / "Work" / "assembly" / "invented.dta"
        dataset.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: dataset.unlink(missing_ok=True))
        pd.DataFrame({"hhid": [1.0, 2.0], "age": [30.0, 40.0]}).to_stata(
            dataset, write_index=False)

        def child_that_changed_the_dataset(*args, **kwargs):
            with open(dataset, "ab") as handle:
                handle.write(b"invented")
            return {"status": "ok", "output": "", "seconds": 0.1}
        tool = self.tool(dataset=dataset, mask=["hhid"], person=False)
        with mock.patch.object(calc, "run_python",
                               child_that_changed_the_dataset):
            answer = tool.call({"code": "df.age.max()"})
        self.assertEqual("changed", answer.status, answer.text)
        self.assertIn("Work/assembly/invented.dta", answer.text)

    def test_the_end_of_the_program_kills_a_running_calculation(self):
        tool = self.tool(time_limit=60)
        done: list = []
        worker = threading.Thread(
            target=lambda: done.append(tool.run(DATASET,
                                                "while True:\n    pass")),
            daemon=True)
        worker.start()
        deadline = time.monotonic() + 20
        while not calc._LIVE_PROCS and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(calc._LIVE_PROCS, "the child did not start")
        procs = list(calc._LIVE_PROCS)
        calc._at_exit()
        worker.join(timeout=20)
        self.assertFalse(worker.is_alive())
        for proc in procs:
            self.assertIsNotNone(proc.poll())
        self.assertNotEqual("ok", done[0].status)

    def test_the_end_of_the_program_reports_a_change_of_a_cut_run(self):
        planted = ROOT / "Data" / "Stata" / "cut_run.dta"
        self.addCleanup(lambda: planted.unlink(missing_ok=True))
        release = threading.Event()

        def child_that_changed_and_waits(*args, **kwargs):
            planted.write_bytes(b"invented")
            release.wait(30)
            return {"status": "ok", "output": "", "seconds": 0.1}
        tool = self.tool()
        errors = io.StringIO()
        with mock.patch.object(calc, "run_python",
                               child_that_changed_and_waits):
            worker = threading.Thread(
                target=lambda: tool.run(DATASET, "df.age.max()"),
                daemon=True)
            worker.start()
            deadline = time.monotonic() + 20
            while not (planted.exists() and calc._ACTIVE) \
                    and time.monotonic() < deadline:
                time.sleep(0.05)
            with mock.patch.object(sys, "__stderr__", errors):
                calc._at_exit()
            release.set()
            worker.join(timeout=20)
        self.assertTrue(tool.off)
        self.assertIn("WARNING", errors.getvalue())
        self.assertIn("new Data/Stata/cut_run.dta", errors.getvalue())
        self.assertTrue(any(entry.get("changed") for entry in self.entries()))


# The parent program of a signal test: it runs one endless read-only
# calculation in a daemon worker thread and prints the pid of the child.
SIGNAL_PARENT = """
import sys, threading, time
sys.path.insert(0, {tools!r})
import calc
tool = calc.Calculator({root!r}, scratch={scratch!r}, log_dir={log!r},
                       per_turn=10, time_limit=60)
threading.Thread(target=lambda: tool.run({dataset!r},
                                         "while True:\\n    pass"),
                 daemon=True).start()
while not calc._LIVE_PROCS:
    time.sleep(0.05)
print(next(iter(calc._LIVE_PROCS)).pid, flush=True)
time.sleep(60)
"""


class TheExitRaceAndTheSignalEnd(_Base):
    """The last guard check. B1: the worker took its change check out of
    the waiting list before its after scan, so a program end during that
    scan lost the report. B2: a signal end of the program (a closed
    terminal window, a kill) left the calculation child running past its
    time limit."""

    def changed_entries(self) -> list[dict]:
        return [e for e in self.entries() if e.get("status") == "changed"]

    @contextlib.contextmanager
    def worker_in_its_after_scan(self, tool, planted):
        """A run in a daemon worker thread. Its invented child writes
        ``planted`` (None writes nothing) and returns as a cancelled run,
        as after a Ctrl-C. The worker then waits in its after scan until
        the test sets the release event."""
        real_watch = calc.watch_state
        ran, in_scan, release = (threading.Event(), threading.Event(),
                                 threading.Event())

        def slow_watch(*args, **kwargs):
            if ran.is_set() and \
                    threading.current_thread() is not threading.main_thread():
                in_scan.set()
                release.wait(30)
            return real_watch(*args, **kwargs)

        def child(*args, **kwargs):
            if planted is not None:
                planted.write_bytes(b"invented")
            ran.set()
            return {"status": "cancelled", "output": "", "seconds": 0.1}

        with mock.patch.object(calc, "watch_state", slow_watch), \
                mock.patch.object(calc, "run_python", child):
            worker = threading.Thread(
                target=lambda: tool.run(DATASET, "df.age.max()"),
                daemon=True)
            worker.start()
            try:
                self.assertTrue(in_scan.wait(20), "no after scan")
                yield worker
            finally:
                release.set()
                worker.join(timeout=20)

    def test_a_program_end_in_the_after_scan_still_reports(self):
        planted = ROOT / "Data" / "Stata" / "race_planted.dta"
        self.addCleanup(lambda: planted.unlink(missing_ok=True))
        tool = self.tool()
        errors = io.StringIO()
        with self.worker_in_its_after_scan(tool, planted):
            with mock.patch.object(sys, "__stderr__", errors):
                calc._at_exit()
            # The end of the interpreter stops a daemon worker after
            # _at_exit, so the report must be complete here.
            self.assertEqual(1, len(self.changed_entries()), self.entries())
            self.assertIn("WARNING", errors.getvalue())
            self.assertIn("new Data/Stata/race_planted.dta",
                          errors.getvalue())
            self.assertTrue(tool.off)
        # The worker found the check taken: one entry, not two.
        self.assertEqual(1, len(self.changed_entries()), self.entries())
        self.assertEqual({}, calc._ACTIVE)

    def test_a_program_end_in_the_after_scan_of_a_read_only_run(self):
        tool = self.tool()
        errors = io.StringIO()
        with self.worker_in_its_after_scan(tool, None):
            with mock.patch.object(sys, "__stderr__", errors):
                calc._at_exit()
        self.assertEqual("", errors.getvalue())
        self.assertEqual([], self.changed_entries())
        self.assertFalse(tool.off)
        self.assertFalse(any("WARNING" in line for line in self.shown))
        self.assertEqual({}, calc._ACTIVE)

    def test_the_end_waits_for_a_worker_that_writes_its_report(self):
        planted = ROOT / "Data" / "Stata" / "race_writing.dta"
        self.addCleanup(lambda: planted.unlink(missing_ok=True))
        real_record = calc.Calculator._record
        writing, go = threading.Event(), threading.Event()

        def slow_record(this, *args, **kwargs):
            if threading.current_thread() is not threading.main_thread():
                writing.set()
                go.wait(30)
            return real_record(this, *args, **kwargs)

        def child(*args, **kwargs):
            planted.write_bytes(b"invented")
            return {"status": "ok", "output": "", "seconds": 0.1}

        tool = self.tool()
        errors = io.StringIO()
        with mock.patch.object(calc, "run_python", child), \
                mock.patch.object(calc.Calculator, "_record", slow_record):
            worker = threading.Thread(
                target=lambda: tool.run(DATASET, "df.age.max()"),
                daemon=True)
            worker.start()
            self.assertTrue(writing.wait(20), "the worker did not report")
            timer = threading.Timer(0.5, go.set)
            timer.start()
            try:
                with mock.patch.object(sys, "__stderr__", errors):
                    calc._at_exit()
                # _at_exit returned after the entry of the worker.
                self.assertTrue(go.is_set())
                self.assertEqual(1, len(self.changed_entries()))
                self.assertIn("WARNING", errors.getvalue())
            finally:
                go.set()
                timer.cancel()
                worker.join(timeout=20)
        self.assertEqual(1, len(self.changed_entries()))
        self.assertEqual({}, calc._ACTIVE)

    def test_a_normal_run_leaves_no_waiting_check(self):
        tool = self.tool()
        self.assertEqual("ok", tool.run(DATASET, "df.age.max()").status)
        self.assertEqual({}, calc._ACTIVE)
        with mock.patch.object(sys, "__stderr__", io.StringIO()) as errors:
            calc._at_exit()
        self.assertEqual("", errors.getvalue())
        self.assertEqual(1, len(self.entries()))

    @unittest.skipIf(os.name == "nt", "the signals of macOS and Linux")
    def test_a_signal_end_of_the_program_leaves_no_child(self):
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGKILL):
            with self.subTest(signal=sig.name):
                script = self.case / f"parent_{sig.name}.py"
                script.write_text(SIGNAL_PARENT.format(
                    tools=str(Path(calc.__file__).parent), root=str(ROOT),
                    scratch=str(self.scratch), log=str(self.log_dir),
                    dataset=DATASET), encoding="utf-8")
                parent = subprocess.Popen(
                    [sys.executable, "-B", str(script)],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
                self.addCleanup(parent.kill)
                child = int(parent.stdout.readline())
                self.addCleanup(_stop_group, child)
                time.sleep(1.5)
                self.assertFalse(_gone(child), "the child ended too early")
                parent.send_signal(sig)
                self.assertEqual(-sig, parent.wait(timeout=20))
                parent.stdout.close()
                deadline = time.monotonic() + 10
                while not _gone(child) and time.monotonic() < deadline:
                    time.sleep(0.1)
                self.assertTrue(_gone(child), "the child still runs")

    def test_code_that_reads_stdin_still_stops_at_once(self):
        # The pipe is for the parent watch. The code reads an empty stdin.
        tool = self.tool(ask=lambda lines: True, time_limit=30)
        started = time.monotonic()
        answer = tool.run(DATASET, "input()")
        self.assertEqual("error", answer.status, answer.text)
        self.assertIn("EOFError", answer.text)
        self.assertLess(time.monotonic() - started, 20)

    def own_limit_job(self, code: str, child_limit: float) -> Path:
        """A job file as run_python writes it."""
        self.scratch.mkdir(parents=True, exist_ok=True)
        job = self.scratch / f"calc_job_own_limit_{len(code)}.json"
        job.write_text(json.dumps({
            "dataset": str(ROOT / DATASET), "columns": None, "code": code,
            "scratch": str(self.scratch), "read_roots": [], "mask": [],
            "masked": False, "root": str(ROOT),
            "readiness": str(calc.READINESS),
            "output_cap": calc.CHILD_OUTPUT_CAP,
            "child_limit": child_limit, "watch_parent": True}),
            encoding="utf-8")
        return job

    def test_the_child_keeps_its_own_time_limit(self):
        # The parent lives and keeps the pipe open, but it does not kill
        # the child, as a stopped program (Ctrl-Z) does not.
        job = self.own_limit_job("while True:\n    pass", 2)
        started = time.monotonic()
        proc = subprocess.Popen(
            [sys.executable, "-B", str(calc.CHILD), str(job)],
            cwd=str(self.scratch), env=calc._child_env(),
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
        self.addCleanup(proc.kill)
        code = proc.wait(timeout=30)
        self.assertLess(time.monotonic() - started, 20)
        if os.name != "nt":
            self.assertEqual(-signal.SIGALRM, code)
        proc.stdin.close()

    def test_a_short_run_ends_as_before_with_the_pipe_open(self):
        job = self.own_limit_job("df.age.max()", 60)
        proc = subprocess.Popen(
            [sys.executable, "-B", str(calc.CHILD), str(job)],
            cwd=str(self.scratch), env=calc._child_env(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, start_new_session=os.name != "nt")
        self.addCleanup(proc.kill)
        self.assertEqual(0, proc.wait(timeout=60))
        err = proc.stderr.read().decode("utf-8", "replace")
        self.assertIn('CALC_STATUS {"status": "ok"', err)
        self.assertTrue(proc.stdout.read().decode().strip().isdigit())
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            stream.close()


def _stop_group(pid: int) -> None:
    """Stop a child that a failed signal test left running."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        pass


class TheChildEnvironment(_Base):
    """SPEC 6.2, guard gap 1: the child gets a small environment, so
    unflagged code cannot read a secret that the parent holds."""

    def test_a_planted_secret_is_not_in_the_child_environment(self):
        # An invented variable and value, not a real secret.
        self.addCleanup(os.environ.pop, "GLD_CALC_PLANTED_SECRET", None)
        os.environ["GLD_CALC_PLANTED_SECRET"] = "invented-token-9988"
        tool = self.tool()
        names = tool.run(DATASET, "sorted(k for k in pd.io.common.os.environ "
                                  "if 'PLANTED' in k)")
        self.assertEqual("ok", names.status, names.text)
        self.assertNotIn("GLD_CALC_PLANTED_SECRET", names.text)
        value = tool.run(DATASET, "pd.io.common.os.environ.get("
                                  "'GLD_CALC_PLANTED_SECRET', 'absent')")
        self.assertEqual("ok", value.status, value.text)
        self.assertIn("absent", value.text)
        self.assertNotIn("9988", value.text)

    def test_the_small_environment_still_runs_the_calculation(self):
        # The other direction: the allowed variables are enough to load the
        # data and run. PATH stays, so the installation is found.
        tool = self.tool()
        answer = tool.run(DATASET, "df.age.mean().round(2)")
        self.assertEqual("ok", answer.status, answer.text)
        path = tool.run(DATASET, "'PATH' in pd.io.common.os.environ")
        self.assertIn("True", path.text)


class TheMaskedDataset(_Base):
    """SPEC 6.2, guard gap 5: a masked mount hides the identifiers in df.
    The code must not read the dataset file again to get the real ids,
    whatever alias it uses."""

    def test_an_alias_reread_of_the_masked_dataset_is_blocked(self):
        tool = self.tool(dataset=ROOT / DATASET, mask=["hhid", "pid"],
                         person=False)
        abs_ds = str(ROOT / DATASET)
        answer = tool.call(
            {"code": f"r = pd.read_stata\nr({abs_ds!r}).hhid.tolist()"})
        self.assertEqual("blocked", answer.status, answer.text)
        self.assertIn("a reread of the masked dataset", answer.text)
        self.assertNotIn("H000", answer.text)
        self.assertEqual([], calc.python_check(
            f"r = pd.read_stata\nr({abs_ds!r}).hhid.tolist()")[1])

    def test_the_masked_frame_still_groups_by_household(self):
        tool = self.tool(dataset=ROOT / DATASET, mask=["hhid", "pid"],
                         person=False)
        answer = tool.call(
            {"code": "df.groupby('hhid').size().max() >= 1, df.hhid.min()"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertNotIn("H000", answer.text)
        self.assertIn("True", answer.text)

    def test_a_masked_mount_reads_no_other_file(self):
        """Round 1 of the check: the masked mounts read the shared scratch
        folder, where a readiness chat run can write the real ids after a
        yes. A masked mount now reads only the Python installation, and
        after a yes in the [s] chat the survey."""
        self.scratch.mkdir(parents=True, exist_ok=True)
        # An invented id that a chat run wrote into the scratch folder.
        (self.scratch / "ids.csv").write_text("hhid\nHZ77777\n",
                                              encoding="utf-8")
        find = self.tool(dataset=ROOT / DATASET, mask=["hhid", "pid"],
                         person=False)
        other = ROOT / "Data" / "Original" / "persons.csv"
        for code in ("r = pd.read_csv\nr('ids.csv').hhid.tolist()",
                     f"r = pd.read_csv\nr({str(other)!r}).hhid.tolist()"):
            with self.subTest(code=code):
                self.assertEqual([], calc.python_check(code)[1])
                answer = find.call({"code": code})
                self.assertEqual("blocked", answer.status, answer.text)
                self.assertIn("a read outside the masked data", answer.text)
                self.assertNotIn("HZ7", answer.text)
                self.assertNotIn("H000", answer.text)
        # The other direction: the chat tool still reads the scratch folder
        # with no flag, and the [s] chat reads a survey file after a yes.
        chat = self.tool().run(DATASET,
                               "r = pd.read_csv\nr('ids.csv').shape")
        self.assertEqual("ok", chat.status, chat.text)
        merge = self.tool().run(
            DATASET, "n = df.groupby('hhid').size().rename('n').reset_index()"
                     "\ndf.merge(n, on='hhid', how='left').n.describe()")
        self.assertEqual("ok", merge.status, merge.text)
        card = self.tool(ask=lambda lines: True, dataset=ROOT / DATASET,
                         mask=["hhid", "pid"])
        code = f"pd.read_csv({str(ROOT / 'Doc' / 'Technical' / 'codes.csv')!r})"
        answer = card.call({"code": code})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("Employed", answer.text)
        # The ordinary read-only work runs with no question in a masked
        # mount, a merge of two frames among it.
        for code in PY_REQUIRED + [
                "df.lstatus.value_counts(dropna=False)",
                "df.groupby('region')['wage'].median()",
                "pd.crosstab(df.sex, df.lstatus, margins=True)",
                "df.age.describe()",
                "n = df.groupby('hhid').size().rename('n').reset_index()\n"
                "df.merge(n, on='hhid', how='left').n.describe()"]:
            with self.subTest(code=code):
                self.assertEqual([], calc.python_check(code)[1])
                answer = find.call({"code": code})
                self.assertEqual("ok", answer.status, answer.text)
                self.assertNotIn("H000", answer.text)

    def test_the_masked_frame_holds_no_real_id_in_memory(self):
        """Round 2 of the check: mask() replaced hhid, but the other
        numeric columns stayed views on the loaded block, so
        df[c].to_numpy().base gave the real ids with no flag. A deep copy
        after the mask breaks the views."""
        path = ROOT / "Data" / "Stata" / "numeric_ids.dta"
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        # Invented ids and values, all of one numeric type, so pyreadstat
        # loads them into one block.
        ids = [7700101.0 + 101 * (i // 3) for i in range(30)]
        pd.DataFrame({"hhid": ids, "age": [20.0 + i for i in range(30)],
                      "wage": [100.0 + i for i in range(30)]}).to_stata(
            path, write_index=False)
        find = self.tool(dataset=path, mask=["hhid"], person=False)
        code = ("print(sorted({float(v) for c in df.columns "
                "for v in (df[c].to_numpy().base.ravel().tolist() "
                "if df[c].to_numpy().base is not None else [])}))")
        self.assertEqual([], calc.python_check(code)[1])
        answer = find.call({"code": code})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertNotIn("7700", answer.text)
        # The other direction: the masked frame still groups by household.
        answer = find.call({"code": "df.groupby('hhid').size().tolist()"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("[3, 3, 3", answer.text)
        self.assertNotIn("7700", answer.text)

    def test_a_reread_by_another_spelling_is_blocked_after_a_yes(self):
        """A check probe: on a file system that ignores case, a reread of
        the masked dataset by its name in capitals returned the real ids
        after a yes. The guard compares the files, not only the names."""
        upper = ROOT / "Data" / "Stata" / "PERSONS.DTA"
        if not upper.exists():
            self.skipTest("this file system tells capitals apart")
        card = self.tool(ask=lambda lines: True, dataset=ROOT / DATASET,
                         mask=["hhid", "pid"])
        answer = card.call(
            {"code": f"pd.read_stata({str(upper)!r}).hhid.tolist()"})
        self.assertEqual("blocked", answer.status, answer.text)
        self.assertIn("a reread of the masked dataset", answer.text)
        self.assertNotIn("H000", answer.text)

    def test_a_link_to_the_masked_dataset_is_blocked_after_a_yes(self):
        """A check probe: after a yes, the code may make a link in the
        scratch folder. A hard link to the dataset is refused, and a
        symlink with a relative target (made from a deeper working folder,
        so its text lands inside the scratch folder) reads as the dataset,
        so its reread is refused."""
        card = self.tool(ask=lambda lines: True, dataset=ROOT / DATASET,
                         mask=["hhid", "pid"])
        self.scratch.mkdir(parents=True, exist_ok=True)
        rel = os.path.relpath(ROOT / DATASET, self.scratch)
        depth = rel.split(os.sep).count("..")
        deep = "/".join(f"d{i}" for i in range(depth))
        up = "/".join([".."] * depth)
        cases = {
            f"import os\nos.link({str(ROOT / DATASET)!r}, 'hard.dta')\n"
            "pd.read_stata('hard.dta').hhid.tolist()":
                "os.link outside the scratch folder",
            f"import os\nos.makedirs({deep!r}, exist_ok=True)\n"
            f"os.chdir({deep!r})\nos.symlink({rel!r}, {up + '/link.dta'!r})\n"
            f"os.chdir({up!r})\nprint('made', os.path.islink('link.dta'))\n"
            "pd.read_stata('link.dta').hhid.tolist()":
                "a reread of the masked dataset",
        }
        for code, reason in cases.items():
            with self.subTest(code=code):
                answer = card.call({"code": code})
                self.assertEqual("blocked", answer.status, answer.text)
                self.assertIn(reason, answer.text)
                self.assertNotIn("H000", answer.text)
        self.assertIn("made True", answer.text)
        # The other direction: in the chat tool, a symlink to a scratch
        # file reads after a yes.
        chat = self.tool(ask=lambda lines: True).run(
            DATASET, "import os\nopen('a.csv', 'w').write('x\\n7\\n')\n"
                     "os.symlink('a.csv', 'b.csv')\n"
                     "pd.read_csv('b.csv').x.tolist()")
        self.assertEqual("ok", chat.status, chat.text)
        self.assertIn("[7]", chat.text)

    def test_a_non_masked_chat_tool_may_reread_its_dataset(self):
        tool = self.tool(ask=lambda lines: True)
        abs_ds = str(ROOT / DATASET)
        answer = tool.run(DATASET, f"r = pd.read_stata\nr({abs_ds!r}).shape")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("(2000, 9)", answer.text)


def _gone(pid: int) -> bool:
    if os.name == "nt":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


class TheTimeLimitAndTheStop(_Base):

    def test_the_time_limit_stops_a_loop_and_the_group_is_gone(self):
        tool = self.tool(ask=lambda lines: True, time_limit=3)
        started = time.monotonic()
        # CHANGED (2026-11-14, the output check): a run that hits the time
        # limit sends no output, so the child writes its pid to a file.
        # CHANGED (2026-11-14, the assert read only the header line): the
        # code prints a mark (INVENTED) before the loop. The answer must
        # hold the note of an unchecked run and not the mark.
        answer = tool.run(DATASET, "import os\nwith open('pid.txt', 'w') as f:"
                                   "\n    f.write(str(os.getpid()))"
                                   "\nprint('MARK-5521', flush=True)"
                                   "\nwhile True:\n    pass")
        took = time.monotonic() - started
        self.assertEqual("timed_out", answer.status, answer.text)
        self.assertIn("time limit of 3 seconds", answer.text)
        self.assertLess(took, 20)
        self.assertNotIn("MARK-5521", answer.text)
        self.assertIn("[The output is not shown", answer.text)
        pid = int((self.scratch / "pid.txt").read_text())
        self.assertTrue(_gone(pid))
        self.assertEqual([], self.job_files())

    def test_a_ctrl_c_in_the_wait_leaves_no_child(self):
        tool = self.tool(ask=lambda lines: True)
        pid_file = self.scratch / "pid.txt"

        def cancelled() -> bool:
            if pid_file.is_file() and pid_file.read_text():
                raise KeyboardInterrupt
            return False

        with self.assertRaises(KeyboardInterrupt):
            tool.run(DATASET, "import os\nwith open('pid.txt', 'w') as f:\n"
                              "    f.write(str(os.getpid()))\n"
                              "while True:\n    pass", cancelled=cancelled)
        pid = int(pid_file.read_text())
        deadline = time.monotonic() + 10
        while not _gone(pid) and time.monotonic() < deadline:
            threading.Event().wait(0.1)
        self.assertTrue(_gone(pid))
        self.assertEqual([], self.job_files())


class ThePack(_Base):

    def test_the_pack_mounts_one_ungated_tool(self):
        registry = ToolRegistry(gate=lambda name, args: self.fail("gated"))
        tool = packs.calc_pack(registry, ROOT, log_dir=self.log_dir,
                               scratch=self.scratch, show=self.shown.append)
        self.assertEqual(["run_calculation"], registry.names())
        schema = registry.schemas()[0]
        self.assertEqual(["path", "code"],
                         schema["input_schema"]["required"])
        self.assertIn("needs a typed yes", schema["description"])
        self.assertIn("World Bank gateway", schema["description"])
        text = registry.execute("run_calculation",
                                {"path": DATASET, "code": "df.age.max()"})
        self.assertTrue(text.startswith("python, Data/Stata/persons.dta"))
        for _ in range(5):
            registry.execute("run_calculation",
                             {"path": DATASET, "code": "df.shape("})
        self.assertIn("already ran 5", registry.execute(
            "run_calculation", {"path": DATASET, "code": "1"}))
        registry.new_turn()
        self.assertEqual(0, tool.calls)

    def test_the_fixed_form_masks_the_keys(self):
        tool = self.tool(dataset=ROOT / DATASET, mask=["hhid", "pid"],
                         person=False)
        schema = tool.schema()
        self.assertEqual(["code"], schema["input_schema"]["required"])
        self.assertNotIn("path", schema["input_schema"]["properties"])
        self.assertIn("does not run", schema["description"])
        answer = tool.call({"code": "df.hhid.min(), df.hhid.max(), "
                                    "df.hhid.nunique(), df.pid.max(), "
                                    "df.groupby('hhid').size().max() > 1"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertNotIn("H000", answer.text)
        self.assertIn("(1, ", answer.text)
        self.assertIn("True", answer.text)

    def test_a_changed_dataset_runs_nothing(self):
        def verify():
            raise RuntimeError("it differs from the confirmed dataset")

        answer = self.tool(dataset=ROOT / DATASET, verify=verify).call(
            {"code": "df.shape"})
        self.assertEqual("load_error", answer.status)
        self.assertIn("it differs from the confirmed dataset", answer.text)
        self.assertEqual([], self.job_files())


if __name__ == "__main__":
    unittest.main()
