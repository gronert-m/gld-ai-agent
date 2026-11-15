"""The operation arithmetic on real Stata storage types (2026-10-08).

Added (2026-10-08, the arithmetic operation). The harness of
test_construction_stata_parity makes every number column a double. A survey
file also holds byte, int, long and float columns, and a float column
stores 1234.56 as 1234.56005859375. So Stata makes two invented .dta files
with byte, int, long, float and double columns, blanks, extended missing
values (.a) and declared "don't know" codes, and saves them in a temporary
folder. Python reads them with python_profiles.read_dta, as the run does
(run_common.py), and the real executor gives the values. A second Stata run
uses the same files, runs the rendered block of each case and asserts each
row. The other direction changes one value of each case, and Stata must
refuse it with "assertion is false".

Owner, 2026-10-08: "We should expouse artihmetic operations for the
variables involving numbers, like wage, like unempldur_l, whours. etc...".
Set GLD_STATA_EXE to a Stata console executable. Every value is invented.
No model call and no network call.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_executor as executor  # noqa: E402
from test_arithmetic import arithmetic_proposal, col, num  # noqa: E402
from test_geo_stata_parity import assertion_lines  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402
from test_template_adapter import both_forms, form_texts, render  # noqa: E402

PASSED = "ARITHMETIC_STORAGE_PASSED"
# The MAKE text of the review's probe (skeptic/min_parity.py), with a divisor
# column dz that holds zeros.
MAKE = r"""
clear
input int y byte mo float yf float h byte d byte w1 byte w2 byte w3 byte w4 byte w5 byte w6 byte w7 int wk long wl float wf float al double rev float c1 int c2
  1  2  1.5   8     5  8 8 8 8 8 . .    4  3000000  1234.56  100   1000    200.5  50
  0  5  0.25  7.5   6  . . 4 4 . . .   10  2500000     0.1     .   1000      .     .
  .  7  .      .    5  8 8 8 8 8 8 8   26        1    99.9    -9      .    100    10
  .  .  .     12.25 .  . . . . . . .   52   100000  1000000.3 25    500    600     .
 99  3  99    99    7  6 6 6 6 6 6 6  999        .       .    50    0.1    0.2    -9
  2 98  2.5   24    7 24 24 24 24 24 24 24   0  2147483     3.14159 0  250      .    10
 .a  4  .a     0    5  . . . . . . .    1       12  50000       .    1e6    0.5    0
  0  0  0     16    7 12 12 12 12 12 12 12  3        7      0      0      0      0     0
  .  0  .     .a    5  0 0 0 0 0 . .    .     5000   12.5      .     -50     20    30
 40 11  40     8    0  . 7 . 7 . 7 .  104       99    99.25   -9    7.5      .     .
  3  .  3.75  10    6  1 2 3 4 5 6 7    5       10   1e7      1e3    1e9    1e8    999
  0 98  0      6.5  3  . . . . . . .    7        .       .     .      .      .     .
  1 .a  1.1    4    7  5 . 5 . 5 . 5    8        0       0    .5     12      3     .
  .  .  .      3    .  . . . . . . .    .        .       .     .      .      .     .
end
replace mo = .a in 13
generate double raw_weight = wf / 1000
replace raw_weight = 1.23456789 in 1
replace raw_weight = . in 3
replace raw_weight = .a in 4
replace raw_weight = -99 in 5
replace raw_weight = 0 in 6
replace raw_weight = .z in 13
save "cases.dta", replace
clear
set obs 3000
set seed 20261008
gen double x = cond(runiform() < 0.1, ., round(runiform() * 1000 - 500, 0.01))
replace x = .a if runiform() < 0.02
gen float yy = cond(runiform() < 0.1, ., runiform() * 60)
gen int z = cond(runiform() < 0.1, ., floor(runiform() * 200) - 50)
replace z = 99 if runiform() < 0.05
gen long v = cond(runiform() < 0.1, ., floor(runiform() * 1e6))
gen byte dz = cond(runiform() < 0.1, ., floor(runiform() * 4))
replace dz = .a if runiform() < 0.02
save "battery.dta", replace
"""

BATTERY = {"divide": [{"subtract": [{"add": [{"multiply": [col("x", "a"), col("yy", "b", "zero")]},
                                             col("z", "c", "zero")]},
                                    col("v", "d", "zero")]}, num(7)]}
BATTERY_TEN = {"round": {"maximum": [
    {"divide": [{"add": [{"multiply": [col("x", "a"), col("yy", "b", "zero")]},
                         col("z", "c", "zero")]}, col("dz", "e")]},
    {"floor": {"minimum": [col("x", "a"), num(-50)]}}]}, "to": 0.5}
# (name, variable, file, formula, declared missing codes)
CASES = [
    ("A 12 x years (int) + months (byte)", "unempldur_l", "cases.dta",
     {"add": [{"multiply": [num(12), col("y", "years", "zero")]},
              col("mo", "months", "zero")]}, {"y": [99], "mo": [98]}),
    ("B 12 x years (float) + months", "unempldur_u", "cases.dta",
     {"add": [{"multiply": [num(12), col("yf", "years", "zero")]},
              col("mo", "months", "zero")]}, {"yf": [99], "mo": [98]}),
    ("C hours per day (float) x days (byte)", "whours", "cases.dta",
     {"multiply": [col("h", "hours per day"), col("d", "days")]}, {"h": [99]}),
    ("D the seven days (byte)", "whours", "cases.dta",
     {"add": [col(f"w{day}", "hours that day", "zero") for day in range(1, 8)]}, {}),
    ("E weeks (int) x 12 / 52", "unempldur_l", "cases.dta",
     {"divide": [{"multiply": [col("wk", "weeks"), num(12)]}, num(52)]}, {"wk": [999]}),
    ("F thousands (long) x 1000", "wage_no_compen", "cases.dta",
     {"multiply": [col("wl", "thousands"), num(1000)]}, {}),
    ("G cash (float) + allowance (float)", "wage_no_compen", "cases.dta",
     {"add": [col("wf", "cash"), col("al", "cash allowance", "zero")]}, {"al": [-9]}),
    ("H revenue (double) - (cost (float) + cost (int))", "wage_no_compen", "cases.dta",
     {"subtract": [col("rev", "cash"), {"add": [col("c1", "cash", "zero"),
                                                col("c2", "cash", "zero")]}]},
     {"c2": [-9, 999]}),
    ("I weeks to months rounded to 1", "unempldur_l", "cases.dta",
     {"round": {"divide": [{"multiply": [col("wk", "weeks"), num(12)]}, num(52)]}, "to": 1},
     {"wk": [999]}),
    ("J the larger of hours / days and the floor of the years", "whours", "cases.dta",
     {"maximum": [{"divide": [col("h", "hours"), col("d", "days")]},
                  {"floor": col("yf", "years", "zero")}]}, {"h": [99]}),
    ("K the smaller of cash and the cost rounded to 0.5", "wage_no_compen", "cases.dta",
     {"minimum": [col("wf", "cash"), {"round": col("c1", "cash"), "to": 0.5}]}, {}),
    ("L battery ((x x yy + z) - v) / 7", "wage_no_compen", "battery.dta", BATTERY,
     {"z": [99]}),
    ("M battery of the ten forms with a byte divisor", "wage_no_compen", "battery.dta",
     BATTERY_TEN, {"z": [99]}),
    *[(f"{variable} thousands (double) x 1000", variable, "cases.dta",
       {"multiply": [col("raw_weight", "thousands of people"), num(1000)]},
       {"raw_weight": [-99]}) for variable in ("weight", "weight_q")],
]


def stata(folder: Path, name: str, text: str) -> str:
    (folder / f"{name}.do").write_text(text, encoding="utf-8")
    subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", f"{name}.do"], cwd=folder,
                   check=True, timeout=300, capture_output=True)
    return (folder / f"{name}.log").read_text(errors="replace")


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class StorageTypeParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import python_profiles  # noqa: PLC0415

        cls.temporary = tempfile.TemporaryDirectory(prefix="gld-arithmetic-dta-")
        cls.folder = Path(cls.temporary.name)
        log = stata(cls.folder, "make", MAKE)
        if "\nr(" in log:
            raise AssertionError(log[-3000:])
        cls.frames = {}
        cls.types = {}
        for name in ("cases.dta", "battery.dta"):
            frame, meta = python_profiles.read_dta(cls.folder / name)
            cls.frames[name] = {str(column): frame[column].to_numpy(copy=False)
                                for column in frame.columns}
            cls.types[name] = {str(column): python_profiles.storage_type(meta, column)
                               for column in frame.columns}

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def values(self, variable, data, formula, codes):
        columns = self.frames[data]
        rows = len(next(iter(columns.values())))
        code = 2 if variable.startswith("unempldur") else 1
        proposal = arithmetic_proposal(variable, formula, codes)
        run = executor.execute_variable(
            proposal, columns, column_types={name: "numeric" for name in columns},
            approved_columns={"lstatus": [code] * rows})
        block = render(proposal, column_types={name: "numeric" for name in columns},
                       available_columns=set(columns))
        return proposal, list(run.result.after[variable]), block, code

    def case_lines(self, case, *, wrong=False):
        name, variable, data, formula, codes = case
        _proposal, values, block, code = self.values(variable, data, formula, codes)
        if wrong:
            index = next(row for row, value in enumerate(values) if value is not None)
            values[index] = values[index] + 1
        return [f"* case: {name}", f'use "{self.folder / data}", clear',
                f"generate double lstatus = {code}", block.rstrip("\n"),
                *assertion_lines(variable, values)]

    def test_the_files_hold_every_storage_type(self):
        kinds = set(self.types["cases.dta"].values()) | set(self.types["battery.dta"].values())
        self.assertTrue({"byte", "int", "long", "float", "double"} <= kinds)
        self.assertEqual("float", self.types["cases.dta"]["wf"])
        self.assertEqual(1234.56005859375, float(self.frames["cases.dta"]["wf"][0]))

    def test_python_and_stata_give_the_same_rows(self):
        # CHANGED (2026-10-28, readable code): each case runs the plain form
        # of its block and then the compiled form (_plain_lines patched to
        # None) when the two texts differ. The arithmetic operation has two
        # forms since the second step of the plain form, so both forms run.
        text = ["clear all", "set more off"]
        rows = 0
        for case in CASES:
            text += both_forms(lambda: self.case_lines(case))
            rows += len(next(iter(self.frames[case[2]].values())))
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        self.assertEqual(14 * 13 + 3000 * 2, rows)

    def test_weight_rescaling_keeps_raw_target_and_extended_missing_values(self):
        from test_weight_arithmetic import preserve_source, scaled_weight

        text = ["clear all", "set more off"]
        for variable in ("weight", "weight_q"):
            columns = {variable: list(self.frames["cases.dta"]["raw_weight"])}
            proposal = preserve_source(scaled_weight(variable, variable))
            execution = executor.execute_variable(
                proposal, columns, column_types={variable: "numeric"})
            values = list(execution.result.after[variable])
            self.assertAlmostEqual(1234.56789, values[0], places=9)
            # CHANGED (2026-11-14, text weight): a weight of 0 becomes
            # missing in Python and in the do-file (the owner's decision of
            # 2026-11-13). The Stata assertions below check the same rows.
            self.assertEqual([None, None, None, None], values[2:6])
            self.assertIsNone(values[12])
            block = render(proposal, column_types={variable: "numeric"},
                           available_columns={variable})
            text += [f'use "{self.folder / "cases.dta"}", clear',
                     f"rename raw_weight {variable}", block.rstrip("\n"),
                     *assertion_lines(variable, values),
                     f"assert {variable}_provided == .a in 4",
                     f"assert {variable}_provided == .z in 13",
                     f"assert {variable}_provided == -99 in 5",
                     f"assert {variable}_provided == 1.23456789 in 1"]
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_new_numeric_targets_agree_with_python_and_hand_calculated_values(self):
        from test_arithmetic_shared import SHARED_CASES
        from test_construction_stata_parity import setup_lines

        text = ["clear all", "set more off"]
        for name, make, columns, approved, expected in SHARED_CASES:
            proposal = make()
            variable = proposal["variable"]
            types = {column: "numeric" for column in columns}
            execution = executor.execute_variable(
                proposal, columns, column_types=types, approved_columns=approved)
            self.assertEqual(expected, list(execution.result.after[variable]), name)
            data = {**columns, **approved}
            block = render(proposal, available_columns=set(columns), column_types=types,
                           labor_age_rule=variable == "lstatus")
            text += [f"* case: {name}", *setup_lines(
                data, {column: "numeric" for column in data}), block.rstrip("\n"),
                *assertion_lines(variable, expected)]
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_new_numeric_target_preserves_extended_missing_values_in_original(self):
        from test_arithmetic_shared import age_months, male_codes

        text = ["clear all", "set more off"]
        for variable, make, raw, missing_code, expected in (
                ("age", age_months, 216, 9999, 18),
                ("male", male_codes, 2, 9, 0)):
            proposal = make(variable)
            proposal["preserve_and_compare"] = {
                "provided_source_ids": [variable],
                "preserved_names": [{"source_id": variable, "name": variable + "_provided"}],
                "comparison": "requested", "reason": "Preserve original values and missing codes."}
            block = render(proposal, available_columns={variable},
                           column_types={variable: "numeric"})
            text += ["clear", f"input double {variable}", str(raw), ".a", ".z",
                     str(missing_code), "end", block.rstrip("\n"),
                     f"assert {variable} == {expected} in 1",
                     f"assert missing({variable}) in 2/4",
                     f"assert {variable}_provided == .a in 2",
                     f"assert {variable}_provided == .z in 3",
                     f"assert {variable}_provided == {missing_code} in 4"]
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_a_python_row_that_differs_fails_in_stata(self):
        for case in CASES:
            for form, lines in form_texts(lambda: self.case_lines(case, wrong=True)):
                with self.subTest(case=case[0], form=form):
                    text = ["clear all", "set more off", *lines, f'display "{PASSED}"']
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()
