"""Flagged code runs with no typed yes, and the guard still holds.

The owner, 2026-11-15: "Calculations should just run, the rename and
movement of file from one to another can be approval-based". 2026-11-16:
"rc25 should change all involving calculation, so thats for all chats!!".

A Calculator with the option flagged "run" runs code with a calculation
flag (a write, a read of another file) with no question. The root folder is
then a read root of each run, and the log keeps the answer "not asked". The
helper read_data(path) of the code loads another data file of the root
folder through the guard. The default "ask" keeps the typed yes of earlier
releases.

Every survey, file, value, label and number in this file is INVENTED. No
test makes a network call or a model call.

Both directions:
- with "run", flagged code and read_data run with a keyboard that raises at
  a question and with no keyboard; no question shows; the log answer is
  "not asked"; a .dta with Latin-1 labels loads through read_data and shows
  one encoding line, and a clean file shows none;
- with "run", the guard still blocks a write outside the scratch folder, a
  read outside the root, the household list and a file of approved values,
  and a masked mount still cannot read its dataset;
- with the default "ask", a yes runs, a no declines and no person refuses;
- calc_pack registers stop_calculation, with no gate, only with a check
  interval.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import calc  # noqa: E402
import household_guard  # noqa: E402
import packs  # noqa: E402
import runlog  # noqa: E402
from registry import ToolRegistry  # noqa: E402

DATASET = "Data/Stata/persons.dta"
OTHER = "Data/Stata/visits.dta"
LATIN = "Data/Stata/latin.dta"
CSV = "Data/Original/visits.csv"
HOUSEHOLD = "Work/household-heads.csv"
HOUSEHOLD_COPY = "Doc/Technical/q1.txt"
VALUES = "Doc/Technical/q9.txt"
VALUE_ROWS = ("VALUE_PLANTED_9921_A", "VALUE_PLANTED_9921_B")
# (the text of the clean file, the text of the Latin-1 file). Each pair has
# one length, so each offset of the file stays correct (the method of the
# read check of 2026-11-19).
SWAPS = ((b"Region of the household", b"Regi\xf3n of the household"),
         (b"North", b"N\xf3rth"))

TMP: tempfile.TemporaryDirectory | None = None
BASE = ROOT = OUTSIDE = Path()
_LOCAL_BEFORE = calc.LOCAL_BASE


def persons(rows: int) -> pd.DataFrame:
    """An INVENTED person file."""
    rng = np.random.default_rng(7)
    return pd.DataFrame({
        "hhid": [f"H{n:05d}" for n in rng.integers(1, 40, rows)],
        "age": rng.integers(0, 91, rows).astype("int16"),
        "region": rng.integers(1, 4, rows).astype("int8"),
    })


def values_text() -> str:
    """A file of approved values, as approved_values.save writes it. All of
    it is INVENTED."""
    record = {"schema_version": "1.0", "variable": "empstat",
              "attempt": "variables/empstat/attempts/one",
              "identity": {"result_revision": "c" * 64},
              "result_revision": "c" * 64, "code": "b" * 64,
              "inputs": {"pins": {}, "household_period": []},
              "rows": len(VALUE_ROWS), "body_sha256": "a" * 64}
    return "\n".join([
        json.dumps(record, sort_keys=True, separators=(",", ":")),
        '{"kinds":["str"],"rows":null}',
        json.dumps(list(VALUE_ROWS), separators=(",", ":"))]) + "\n"


def setUpModule() -> None:  # noqa: N802 - the unittest name
    global TMP, BASE, ROOT, OUTSIDE
    TMP = tempfile.TemporaryDirectory()
    BASE = Path(TMP.name).resolve()
    calc.LOCAL_BASE = BASE / "local"
    ROOT = BASE / "INV_2024_LFS"
    stata = ROOT / "Data" / "Stata"
    stata.mkdir(parents=True)
    persons(60).to_stata(stata / "persons.dta", write_index=False)
    visits = pd.DataFrame({"hhid": ["H00001", "H00002", "H00003"],
                           "visits": [2, 1, 4]})
    visits.to_stata(ROOT / OTHER, write_index=False)
    (ROOT / "Data" / "Original").mkdir(parents=True)
    visits.to_csv(ROOT / CSV, index=False)
    persons(30).to_stata(
        stata / "clean.dta", version=118, write_index=False,
        variable_labels={"region": "Region of the household"},
        value_labels={"region": {1: "North", 2: "South", 3: "West"}})
    raw = (stata / "clean.dta").read_bytes()
    for old, new in SWAPS:
        assert len(old) == len(new) and raw.count(old) == 1, old
        raw = raw.replace(old, new)
    (ROOT / LATIN).write_bytes(raw)
    (ROOT / "Work").mkdir()
    (ROOT / HOUSEHOLD).write_text(
        ",".join(household_guard.HEADER) + "\nH00001,1,2,1,invented\n",
        encoding="utf-8")
    (ROOT / "Doc" / "Technical").mkdir(parents=True)
    (ROOT / HOUSEHOLD_COPY).write_text(
        ",".join(household_guard.HEADER) + "\nH00002,1,2,1,invented\n",
        encoding="utf-8")
    (ROOT / VALUES).write_text(values_text(), encoding="utf-8")
    OUTSIDE = BASE / "outside"
    OUTSIDE.mkdir()
    (OUTSIDE / "secret.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (ROOT / "Data" / "link_out.csv").symlink_to(OUTSIDE / "secret.csv")


def tearDownModule() -> None:  # noqa: N802
    calc.close_processes()
    calc.LOCAL_BASE = _LOCAL_BEFORE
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


def raising_ask(lines):
    """A keyboard that raises at a question."""
    raise AssertionError("no question may be asked: " + " / ".join(lines))


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.case = Path(tempfile.mkdtemp(dir=BASE))
        self.scratch = ROOT / "Work" / "calc_scratch" / self.case.name
        self.log_dir = self.case / "log"
        self.shown: list[str] = []
        self.addCleanup(shutil.rmtree, self.case, True)
        self.addCleanup(shutil.rmtree, self.scratch, True)
        # The encoding line shows one time for each dataset in a program,
        # so each test starts with none shown.
        calc._ENCODING_SHOWN.clear()

    def tool(self, ask=None, **options) -> calc.Calculator:
        options.setdefault("per_turn", 1000)
        return calc.Calculator(ROOT, scratch=self.scratch,
                               log_dir=self.log_dir, ask=ask,
                               show=self.shown.append, **options)

    def entries(self) -> list[dict]:
        return list(runlog.read_entries(self.log_dir / "calc_log.jsonl"))


class TheOption(_Base):

    def test_the_default_is_ask_and_a_wrong_form_is_refused(self):
        self.assertEqual("ask", self.tool().flagged)
        self.assertEqual("run", self.tool(flagged="run").flagged)
        with self.assertRaises(ValueError):
            self.tool(flagged="always")

    def test_read_data_is_a_flag(self):
        _, flags = calc.python_check("other = read_data('Data/x.dta')")
        self.assertEqual(["read_data reads another data file"],
                         [flag["reason"] for flag in flags])
        # The other direction: code that only reads the frame has no flag.
        self.assertEqual([], calc.python_check("df.age.mean()")[1])

    def test_the_schema_says_the_rule_of_each_form(self):
        run = self.tool(flagged="run").schema()["description"]
        self.assertIn("runs at once, with no question", run)
        self.assertIn("read_data(path, columns=None) loads another data "
                      "file of the survey", run)
        self.assertIn("a read outside the survey", run)
        self.assertNotIn("needs a typed yes", run)
        self.assertTrue(run.startswith(
            "Run a short read-only Python calculation on one dataset and "
            "get what it prints."))
        self.assertIn("needs a typed yes", self.tool().schema()["description"])
        fixed = self.tool(dataset=ROOT / DATASET, mask=["hhid"],
                          flagged="run").schema()["description"]
        self.assertIn("runs at once, with no question", fixed)
        self.assertIn("The code cannot read the confirmed dataset again.",
                      fixed)
        for person, words in ((False, "does not run"),
                              (True, "needs a typed yes")):
            with self.subTest(person=person):
                text = self.tool(dataset=ROOT / DATASET, mask=["hhid"],
                                 person=person).schema()["description"]
                self.assertIn(words, text)
                self.assertNotIn("runs at once", text)


class FlaggedCodeRuns(_Base):

    def test_flagged_code_runs_with_a_raising_keyboard_and_with_none(self):
        before = snapshot(ROOT)
        for ask in (raising_ask, None):
            with self.subTest(ask=ask):
                answer = self.tool(ask=ask, flagged="run").run(
                    DATASET, "df.head().to_csv('out.csv')\n'written'")
                self.assertEqual("ok", answer.status, answer.text)
                self.assertIn("'written'", answer.text)
                self.assertTrue((self.scratch / "out.csv").is_file())
                (self.scratch / "out.csv").unlink()
        self.assertEqual(before, snapshot(ROOT))
        entries = self.entries()
        self.assertEqual(["not asked", "not asked"],
                         [entry["answer"] for entry in entries])
        self.assertEqual(["line 1: to_csv writes a file"],
                         entries[0]["flags"])
        self.assertFalse(any("RUN a Python calculation" in line
                             for line in self.shown), self.shown)

    def test_read_data_loads_another_file_of_the_root(self):
        for ask in (raising_ask, None):
            tool = self.tool(ask=ask, flagged="run")
            with self.subTest(ask=ask):
                answer = tool.run(
                    DATASET, f"other = read_data({OTHER!r})\n"
                             "int(other.visits.sum()), len(df)")
                self.assertEqual("ok", answer.status, answer.text)
                self.assertIn("(7, 60)", answer.text)
                answer = tool.run(DATASET, f"read_data({CSV!r}, "
                                           "columns=['visits']).shape")
                self.assertEqual("ok", answer.status, answer.text)
                self.assertIn("(3, 1)", answer.text)
        self.assertEqual({"not asked"},
                         {entry["answer"] for entry in self.entries()})

    def test_another_file_also_reads_with_pandas(self):
        # The root folder is a read root of each run with "run".
        answer = self.tool(flagged="run").run(
            DATASET, f"len(pd.read_csv({str(ROOT / CSV)!r}))")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("3", answer.text)

    def test_a_latin1_file_loads_and_shows_one_encoding_line(self):
        tool = self.tool(flagged="run")
        for _ in range(2):
            answer = tool.run(DATASET, f"len(read_data({LATIN!r}))")
            self.assertEqual("ok", answer.status, answer.text)
            self.assertIn("30", answer.text)
        lines = [line for line in self.shown if "is not in UTF-8" in line]
        self.assertEqual([calc.ENCODING_LINE.format(path=LATIN,
                                                    encoding="cp1252")],
                         lines)
        self.assertEqual([[LATIN, "cp1252"]],
                         self.entries()[0]["read_encodings"])
        # The other direction: a clean file shows no encoding line, and its
        # log entry names no encoding.
        self.shown.clear()
        answer = tool.run(DATASET, f"len(read_data({OTHER!r}))")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertFalse(any("is not in UTF-8" in line
                             for line in self.shown), self.shown)
        self.assertNotIn("read_encodings", self.entries()[-1])

    def test_a_forged_encoding_list_shows_no_line_outside_the_root(self):
        tool = self.tool(flagged="run")
        result = {"read_encodings": [["../outside/secret.csv", "cp1252"],
                                     [LATIN, "not a name!"], "text",
                                     [OTHER, "latin1"]]}
        self.assertEqual([[OTHER, "latin1"]], tool._read_encodings(result))


class TheGuardStillHolds(_Base):

    def blocked(self, code: str) -> calc.Answer:
        answer = self.tool(ask=raising_ask, flagged="run").run(DATASET, code)
        self.assertEqual("blocked", answer.status, answer.text)
        return answer

    def test_a_write_outside_the_scratch_folder(self):
        before = snapshot(ROOT)
        for code in (f"df.to_csv({str(ROOT / 'Data' / 'new.csv')!r})",
                     f"df.to_csv({str(OUTSIDE / 'new.csv')!r})",
                     f"import os\nos.remove({str(ROOT / CSV)!r})"):
            with self.subTest(code=code):
                self.assertIn("outside the scratch folder",
                              self.blocked(code).text)
        self.assertEqual(before, snapshot(ROOT))
        self.assertFalse((OUTSIDE / "new.csv").exists())

    def test_a_read_outside_the_root(self):
        cases = {
            f"pd.read_csv({str(OUTSIDE / 'secret.csv')!r})":
                "a read outside the data and the scratch folder",
            "read_data('../outside/secret.csv')":
                "a read outside the root folder",
            f"read_data({str(OUTSIDE / 'secret.csv')!r})":
                "a read outside the root folder",
            "read_data('Data/link_out.csv')":
                "a read outside the root folder",
        }
        for code, reason in cases.items():
            with self.subTest(code=code):
                self.assertIn(reason, self.blocked(code).text)

    def test_the_household_list_and_a_file_of_approved_values(self):
        cases = {
            f"read_data({HOUSEHOLD!r})": "the household list",
            f"read_data({HOUSEHOLD_COPY!r})": "the household list",
            f"pd.read_csv({str(ROOT / HOUSEHOLD)!r})": "the household list",
            f"read_data({VALUES!r})": "a file of approved values",
            f"print(open({str(ROOT / VALUES)!r}).read())":
                "a file of approved values",
        }
        for code, reason in cases.items():
            with self.subTest(code=code):
                answer = self.blocked(code)
                self.assertIn(reason, answer.text)
                self.assertNotIn("H0000", answer.text)
                for value in VALUE_ROWS:
                    self.assertNotIn(value, answer.text)

    def test_a_masked_mount_with_run_cannot_read_its_dataset(self):
        tool = self.tool(ask=raising_ask, flagged="run",
                         dataset=ROOT / DATASET, mask=["hhid"])
        for code in (f"read_data({DATASET!r})",
                     f"pd.read_stata({str(ROOT / DATASET)!r})"):
            with self.subTest(code=code):
                answer = tool.call({"code": code})
                self.assertEqual("blocked", answer.status, answer.text)
                self.assertIn("a reread of the masked dataset", answer.text)
                self.assertNotIn("H000", answer.text)
        # The other direction: flagged code and another file of the root
        # still run in the masked mount, with no question.
        answer = tool.call({"code": f"read_data({OTHER!r}).visits.max()"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("4", answer.text)
        answer = tool.call({"code": "df.hhid.max()"})
        self.assertNotIn("H000", answer.text)
        self.assertEqual("not asked", self.entries()[-2]["answer"])


class TheDefaultStillAsks(_Base):

    def test_a_yes_runs_a_no_declines_and_no_person_refuses(self):
        code = f"len(read_data({OTHER!r}))"
        asked: list = []
        answer = self.tool(ask=lambda lines: asked.append(lines) or True).run(
            DATASET, code)
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("3", answer.text)
        self.assertEqual("RUN a Python calculation on " + DATASET,
                         asked[0][0])
        self.assertIn("  line 1: read_data reads another data file",
                      asked[0])
        answer = self.tool(ask=lambda lines: False).run(DATASET, code)
        self.assertEqual("declined", answer.status)
        answer = self.tool(ask=lambda lines: None).run(DATASET, code)
        self.assertEqual("refused_no_person", answer.status)
        answer = self.tool().run(DATASET, "df.to_csv('out.csv')")
        self.assertEqual("refused_no_person", answer.status)
        self.assertIn("No person is here to type yes", answer.text)
        self.assertFalse((self.scratch / "out.csv").exists())
        self.assertEqual(["yes", "no", "no person", "no person"],
                         [entry["answer"] for entry in self.entries()])

    def test_with_no_yes_the_root_is_no_read_root(self):
        # Code with no flag that reaches a reader by another name gets no
        # read root with the default form.
        answer = self.tool().run(
            DATASET, f"pd.io.common.os.listdir({str(ROOT / 'Doc')!r})")
        self.assertEqual("blocked", answer.status, answer.text)
        self.assertIn("a folder listing outside", answer.text)
        # The other direction: with "run" the same code lists the folder.
        answer = self.tool(flagged="run").run(
            DATASET, f"pd.io.common.os.listdir({str(ROOT / 'Doc')!r})")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("Technical", answer.text)


class ThePack(_Base):

    def test_the_defaults_mount_one_tool(self):
        registry = ToolRegistry(gate=lambda name, args: self.fail("gated"))
        tool = packs.calc_pack(registry, ROOT, log_dir=self.log_dir,
                               scratch=self.scratch)
        self.assertEqual(["run_calculation"], registry.names())
        self.assertEqual(("ask", None), (tool.flagged, tool.check_seconds))

    def test_a_check_interval_adds_stop_calculation_with_no_gate(self):
        registry = ToolRegistry(gate=lambda name, args: self.fail("gated"))
        tool = packs.calc_pack(registry, ROOT, log_dir=self.log_dir,
                               scratch=self.scratch, show=self.shown.append,
                               check_seconds=40, flagged="run",
                               ask=raising_ask)
        self.assertEqual(["run_calculation", "stop_calculation"],
                         registry.names())
        self.assertEqual(("run", 40), (tool.flagged, tool.check_seconds))
        schemas = {schema["name"]: schema for schema in registry.schemas()}
        self.assertEqual({}, schemas["stop_calculation"]["input_schema"][
            "properties"])
        self.assertEqual(["path", "code"], schemas["run_calculation"][
            "input_schema"]["required"])
        self.assertEqual(calc.TEXTS["idle"],
                         registry.execute("stop_calculation", {}))
        text = registry.execute("run_calculation", {
            "path": DATASET, "code": "df.to_csv('out.csv')\n'written'"})
        self.assertIn("'written'", text)
        self.assertTrue((self.scratch / "out.csv").is_file())


if __name__ == "__main__":
    unittest.main()
