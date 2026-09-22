"""The interpreter against real Stata, number for number.

This is the pre-proof of the step 4 fidelity idea: the block on the
card is the thing that runs, in Python through the engine and in Stata
in batch, and the two must agree. The test writes the hand-made
fixtures to .dta, runs one shared block plus measurement lines through
the existing guarded runner, reads the counts back from the log
through display markers, and asserts the interpreter's numbers equal
Stata's.

The measured traps: missing sorts high (with and without the guard),
arithmetic on a missing operand, the extended missing codes, inlist
and inrange with missing, cond with a missing condition, string
equality, missing as true to if and to the logical operators, float
storage of the default gen, the rounding functions, integer
truncation, and the m:1 merge.

The whole class is skipped on a machine without Stata. No model and
no network.
"""
from __future__ import annotations

import math
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pyreadstat  # noqa: E402

import engine  # noqa: E402
import engine_fixtures as fx  # noqa: E402
import stata_exec  # noqa: E402

STATA = stata_exec.find_stata_exe()

_LINE = re.compile(rf"^{fx.MARKER} (\S+) +(\S+)\s*$", re.MULTILINE)


def read_markers(log_text: str) -> dict[str, float]:
    return {name: float(value)
            for name, value in _LINE.findall(log_text)}


@unittest.skipUnless(STATA, "Stata is not installed here")
class TestTheInterpreterAgreesWithStata(unittest.TestCase):
    """One batch Stata run, one engine run, the same block, and every
    measured number equal."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        survey = Path(cls._tmp.name) / "ENG_2026_FIX"
        stata_dir = survey / "Data" / "Stata"
        stata_dir.mkdir(parents=True)
        data_path = stata_dir / fx.DATA_NAME
        crosswalk_path = stata_dir / fx.CROSSWALK_NAME
        pyreadstat.write_dta(fx.agreement_frame(), str(data_path))
        pyreadstat.write_dta(fx.crosswalk_frame(), str(crosswalk_path))

        cls.result = stata_exec.run_guarded(
            survey, fx.stata_code(str(data_path), str(crosswalk_path)),
            STATA)
        log_path = cls.result.get("log_path")
        log_text = Path(log_path).read_text(encoding="utf-8",
                                            errors="replace") \
            if log_path else ""
        cls.stata_numbers = read_markers(log_text)
        cls.log_tail = log_text[-2000:]

        cls.ran = engine.execute(fx.agreement_frame(),
                                 fx.agreement_block(str(crosswalk_path)),
                                 using=stata_dir)
        cls.frame = cls.ran["frame"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_guarded_run_finished(self):
        self.assertFalse(self.result.get("refused"), self.result)
        self.assertFalse(self.result.get("timed_out"), self.result)
        expected = (len(fx.COUNT_CONDITIONS) + 2 * len(fx.MEAN_COLUMNS)
                    + 2)
        self.assertEqual(expected, len(self.stata_numbers),
                         f"markers missing; log tail:\n{self.log_tail}")

    def test_every_count_agrees(self):
        for name, condition in fx.COUNT_CONDITIONS:
            with self.subTest(name=name, condition=condition):
                mine = engine.universe_counts(self.frame, condition,
                                              "id")["inside"]["rows"]
                self.assertEqual(self.stata_numbers[name], mine,
                                 f"{name}: count if {condition}")

    def test_every_mean_agrees(self):
        for column in fx.MEAN_COLUMNS:
            with self.subTest(column=column):
                mine = engine.stats(self.frame, column, categorical=False)
                self.assertEqual(self.stata_numbers[f"n_{column}"],
                                 mine["n"], column)
                self.assertTrue(
                    math.isclose(self.stata_numbers[f"mean_{column}"],
                                 mine["mean"], rel_tol=1e-12,
                                 abs_tol=1e-12),
                    f"{column}: Stata "
                    f"{self.stata_numbers[f'mean_{column}']} versus "
                    f"engine {mine['mean']}")

    def test_the_weighted_mean_agrees(self):
        mine = engine.stats(self.frame, "wage", weight=fx.WEIGHT_COLUMN,
                            categorical=False)
        # Stata's r(N) under an analytic weight counts the rows.
        self.assertEqual(self.stata_numbers["n_wage_w"], 9)
        self.assertTrue(
            math.isclose(self.stata_numbers["mean_wage_w"], mine["mean"],
                         rel_tol=1e-12),
            f"weighted mean: Stata {self.stata_numbers['mean_wage_w']} "
            f"versus engine {mine['mean']}")

    def test_the_trap_is_the_trap(self):
        """The missing-sorts-high trap, on both sides: "age > 98"
        catches the two missing ages; the guarded form does not."""
        self.assertEqual(4, self.stata_numbers["trap_raw"])
        self.assertEqual(4, self.stata_numbers["topcode_n"])
        self.assertEqual(2, self.stata_numbers["topcode2_n"])
        self.assertEqual(
            4, engine.universe_counts(self.frame, "age > 98",
                                      "id")["inside"]["rows"])
        self.assertEqual(
            2, engine.universe_counts(self.frame,
                                      "age > 98 & age != .",
                                      "id")["inside"]["rows"])
