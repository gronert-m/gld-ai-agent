"""The calc tool reads no file of approved values (2026-11-12).

The harmonization run saves the approved values of each variable in
Work/harmonization/approved-values. After a typed yes, the code of a
calculation can read the files of the survey. A values file stays out: the
tool refuses it as its dataset, and the guard of the child blocks a read of
it, by its folder and by its first line. The other direction is tested too:
a normal text file of Work reads after the yes, and a folder list shows the
name of the values file.

The rule is row_values_guard.holds_row_values (Codes/readiness). The other
tool families are tested in Codes/readiness/tests/test_row_values_guard.py.

Every survey, file and value in here is invented. No model call and no
network call happen.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import calc  # noqa: E402
import row_values_guard  # noqa: E402

DATASET = "Data/Stata/persons.dta"
VALUES = ("VALUE_PLANTED_4471_A", "VALUE_PLANTED_4471_B")
FOLDER = "Work/harmonization/approved-values"
PLANTED = f"{FOLDER}/empstat.jsonl"
COPY = "Doc/Technical/q9.txt"
OTHER = "Work/harmonization/notes.txt"


def values_text() -> str:
    """The three lines of a values file, as approved_values.save writes
    them. All of it is invented."""
    record = {"schema_version": "1.0", "variable": "empstat",
              "attempt": "variables/empstat/attempts/one",
              "identity": {"result_revision": "c" * 64},
              "result_revision": "c" * 64, "code": "b" * 64,
              "inputs": {"pins": {}, "household_period": []},
              "rows": len(VALUES), "body_sha256": "a" * 64}
    return "\n".join([
        json.dumps(record, sort_keys=True, separators=(",", ":")),
        '{"kinds":["str"],"rows":null}',
        json.dumps(list(VALUES), separators=(",", ":"))]) + "\n"


class TheCalcToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.root = self.base / "FAKE_2024_LFS"
        (self.root / "Data" / "Stata").mkdir(parents=True)
        pd.DataFrame({"pid": [1, 2, 3], "age": [30, 41, 52]}).to_stata(
            self.root / DATASET, write_index=False)
        for name in (PLANTED, COPY):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(values_text(), encoding="utf-8")
        (self.root / OTHER).write_text("INVENTED_NOTE_ROW\n", encoding="utf-8")
        self.scratch = self.root / "Work" / "calc_scratch"

    def tool(self, ask=None) -> calc.Calculator:
        return calc.Calculator(self.root, scratch=self.scratch,
                               log_dir=self.base / "log", ask=ask,
                               show=lambda _line: None, per_turn=1000)

    def test_a_values_file_is_no_dataset_of_the_tool(self):
        tool = self.tool(ask=lambda lines: True)
        for path in (PLANTED, COPY):
            with self.subTest(path=path):
                answer = tool.run(path, "df.shape")
                self.assertEqual("refused", answer.status, answer.text)
                self.assertEqual(row_values_guard.REASON, answer.text)
        # The other direction: the dataset of the survey still runs.
        answer = tool.run(DATASET, "df.age.max()")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("52", answer.text)

    def test_the_code_reads_no_values_file_after_a_yes(self):
        tool = self.tool(ask=lambda lines: True)
        for path in (PLANTED, COPY):
            for code in (f"print(open({str(self.root / path)!r}).read())",
                         f"pd.read_json({str(self.root / path)!r}, lines=True)"):
                with self.subTest(path=path, code=code):
                    answer = tool.run(DATASET, code)
                    self.assertEqual("blocked", answer.status, answer.text)
                    self.assertIn("a file of approved values", answer.text)
                    for value in VALUES:
                        self.assertNotIn(value, answer.text)

    def test_a_normal_file_of_work_reads_and_the_folder_lists(self):
        tool = self.tool(ask=lambda lines: True)
        answer = tool.run(DATASET, f"print(open({str(self.root / OTHER)!r}).read())")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("INVENTED_NOTE_ROW", answer.text)
        answer = tool.run(
            DATASET, f"import os\nprint(os.listdir({str(self.root / FOLDER)!r}))")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("empstat.jsonl", answer.text)


if __name__ == "__main__":
    unittest.main()
