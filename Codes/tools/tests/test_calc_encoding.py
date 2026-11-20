"""A .dta whose text is not UTF-8 loads in run_calculation (2026-11-19).

On a laptop, the read of a survey file stopped with UnicodeDecodeError,
because its labels are in a Windows code page. The child now reads such a
file again as cp1252, and then as latin1 (calc_child.read_stata). The log
keeps the encoding, and one dim line names it one time for each dataset.

Every dataset, label and number in this file is INVENTED. The files are
made by the method of the read check of 2026-11-19: pandas writes a clean
Stata 118 file, and then each text of SWAPS changes to a text of the same
length, so each offset of the file stays correct.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import calc  # noqa: E402
import calc_child  # noqa: E402
import runlog  # noqa: E402

ROWS = 400  # INVENTED
# (the text in the clean file, the text in the bad file). Two variable
# labels and three value labels get the Latin-1 byte 0xF3.
SWAPS = (
    (b"Region of the household", b"Regi\xf3n of the household"),
    (b"Education level", b"Educati\xf3n level"),
    (b"Region two", b"Regi\xf3n tw\xf3"),
    (b"North", b"N\xf3rth"),
    (b"Formacion basic", b"Formaci\xf3n basic"),
)
# A byte that cp1252 does not have. Only latin1 reads it.
SWAPS_81 = ((b"North", b"N\x81rth"),)


def frame() -> pd.DataFrame:
    """An INVENTED survey of ROWS rows."""
    rng = np.random.default_rng(20261119)
    return pd.DataFrame({
        "hhid": [f"H{n:05d}" for n in rng.integers(1, 90, ROWS)],
        "region": rng.integers(1, 5, ROWS).astype("int8"),
        "age": rng.integers(0, 91, ROWS).astype("int16"),
        "educ": rng.integers(1, 4, ROWS).astype("int8"),
        "weight": rng.uniform(50.0, 900.0, ROWS),
    })


def write_clean(path: Path) -> bytes:
    frame().to_stata(
        path, version=118, write_index=False,
        variable_labels={"hhid": "Household identifier",
                         "region": "Region of the household",
                         "age": "Age in years", "educ": "Education level",
                         "weight": "Population weight"},
        value_labels={"region": {1: "North", 2: "Region two", 3: "South",
                                 4: "West"},
                      "educ": {1: "None", 2: "Formacion basic",
                               3: "Higher"}},
        data_label="INVENTED survey")
    return path.read_bytes()


def swapped(raw: bytes, swaps) -> bytes:
    for old, new in swaps:
        assert len(old) == len(new) and raw.count(old) == 1, old
        raw = raw.replace(old, new)
    return raw


class _Files(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="calc_encoding_"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = self.dir / "INV_2025_LFS"
        self.root.mkdir()
        raw = write_clean(self.root / "clean.dta")
        (self.root / "bad.dta").write_bytes(swapped(raw, SWAPS))
        (self.root / "bad81.dta").write_bytes(swapped(raw, SWAPS_81))
        self.lines: list[str] = []
        self.expected = frame()

    def tool(self, name: str | None = None, **options) -> calc.Calculator:
        dataset = {"dataset": self.root / name} if name else {}
        return calc.Calculator(self.root, scratch=self.dir / "scratch",
                               log_dir=self.dir / "logs", survey_id="INV",
                               show=self.lines.append, **dataset, **options)

    def entries(self) -> list[dict]:
        return list(runlog.read_entries(self.dir / "logs" / "calc_log.jsonl"))

    def encoding_lines(self) -> list[str]:
        return [line for line in self.lines if "is not in UTF-8" in line]


class TheFixture(_Files):

    def test_the_plain_read_of_the_bad_file_fails(self):
        with self.assertRaises(UnicodeDecodeError):
            pyreadstat.read_dta(str(self.root / "bad.dta"))
        with self.assertRaises(UnicodeDecodeError):
            pyreadstat.read_dta(str(self.root / "bad.dta"),
                                metadataonly=True)
        # The clean file reads with the default encoding.
        df, _ = pyreadstat.read_dta(str(self.root / "clean.dta"))
        self.assertEqual(ROWS, len(df))


class TheCalculation(_Files):

    CODE = "print(int((df['region'] == 1).sum()), len(df))"

    def expected_line(self) -> str:
        return f"{int((self.expected['region'] == 1).sum())} {ROWS}"

    def test_a_bad_file_loads_with_columns_and_with_none(self):
        tool = self.tool("bad.dta")
        for columns in (["region", "age"], None):
            with self.subTest(columns=columns):
                answer = tool.call({"code": self.CODE, "columns": columns})
                self.assertEqual("ok", answer.status, answer.text)
                self.assertIn(self.expected_line(), answer.text)
        entries = self.entries()
        self.assertEqual(["cp1252", "cp1252"],
                         [entry.get("encoding") for entry in entries])
        self.assertEqual(["ok", "ok"],
                         [entry.get("status") for entry in entries])

    def test_the_labels_read_as_cp1252(self):
        tool = self.tool("bad.dta")
        answer = tool.call({"code": "print(labels['region'][1], "
                                    "varlabels['educ'])"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("Nórth Educatión level", answer.text)

    def test_the_dim_line_shows_one_time_in_two_calls(self):
        tool = self.tool("bad.dta")
        tool.call({"code": "len(df)"})
        tool.call({"code": "len(df)", "columns": ["age"]})
        self.assertEqual(
            ["calculation: bad.dta is not in UTF-8. The tool read its text "
             "as cp1252. A label can show a wrong character."],
            self.encoding_lines(), self.lines)
        # A second Calculator of the program on the same file shows no new
        # line either.
        self.tool("bad.dta").call({"code": "len(df)"})
        self.assertEqual(1, len(self.encoding_lines()), self.lines)

    def test_the_chat_form_reads_the_bad_file_too(self):
        answer = self.tool().run("bad.dta", self.CODE, ["region"])
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn(self.expected_line(), answer.text)
        self.assertEqual(1, len(self.encoding_lines()), self.lines)

    def test_a_clean_file_shows_no_line(self):
        tool = self.tool("clean.dta")
        for columns in (["region"], None):
            answer = tool.call({"code": self.CODE, "columns": columns})
            self.assertEqual("ok", answer.status, answer.text)
            self.assertIn(self.expected_line(), answer.text)
        self.assertEqual([], self.encoding_lines(), self.lines)
        self.assertEqual(["default", "default"],
                         [entry.get("encoding") for entry in self.entries()])

    def test_a_byte_that_cp1252_lacks_reads_as_latin1(self):
        tool = self.tool("bad81.dta")
        answer = tool.call({"code": self.CODE, "columns": ["region"]})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn(self.expected_line(), answer.text)
        self.assertEqual("latin1", self.entries()[-1].get("encoding"))
        self.assertEqual(["calculation: bad81.dta is not in UTF-8. The tool "
                          "read its text as latin1. A label can show a "
                          "wrong character."], self.encoding_lines())

    def test_the_step_line_and_the_status_line_carry_the_encoding(self):
        live: dict = {}
        result = calc.run_python(self.root / "bad.dta", "len(df)",
                                 self.dir / "scratch", live=live)
        self.assertEqual("ok", result["status"], result)
        self.assertEqual("cp1252", result["encoding"])
        self.assertEqual("cp1252", live["loaded"]["encoding"])


class TheReadHelper(_Files):

    def test_the_order_is_one_constant(self):
        self.assertEqual((None, "WINDOWS-1252", "LATIN1"),
                         calc_child.DTA_ENCODINGS)

    def test_each_failed_try_gives_the_error_of_the_first_try(self):
        first = UnicodeDecodeError("utf-8", b"\xf3", 0, 1, "invented")
        tried = []

        def fake(path, **options):
            tried.append(options.get("encoding"))
            if options.get("encoding") is None:
                raise first
            raise ValueError("an INVENTED error of a later try")

        with mock.patch.object(pyreadstat, "read_dta", fake):
            with self.assertRaises(UnicodeDecodeError) as caught:
                calc_child.read_stata("invented.dta")
        self.assertIs(first, caught.exception)
        self.assertEqual([None, "WINDOWS-1252", "LATIN1"], tried)

    def test_another_error_of_the_default_try_goes_up_at_once(self):
        tried = []

        def fake(path, **options):
            tried.append(options.get("encoding"))
            raise OSError("an INVENTED read error")

        with mock.patch.object(pyreadstat, "read_dta", fake):
            with self.assertRaises(OSError):
                calc_child.read_stata("invented.dta")
        self.assertEqual([None], tried)

    def test_the_found_encoding_goes_first(self):
        df, _, encoding = calc_child.read_stata(
            str(self.root / "bad.dta"), prefer="cp1252", usecols=["age"])
        self.assertEqual("cp1252", encoding)
        self.assertEqual(ROWS, len(df))
        _, _, encoding = calc_child.read_stata(str(self.root / "clean.dta"))
        self.assertEqual("default", encoding)

    def test_a_sav_read_stays_as_today(self):
        path = self.root / "persons.sav"
        pyreadstat.write_sav(pd.DataFrame({"age": [21.0, 34.0]}), str(path))
        found: dict = {}
        with mock.patch.object(calc_child, "read_stata") as helper:
            df, _, _ = calc_child.load({"dataset": str(path),
                                        "columns": ["age"]}, found)
        helper.assert_not_called()
        self.assertEqual(2, len(df))
        self.assertEqual({}, found)


if __name__ == "__main__":
    unittest.main()
