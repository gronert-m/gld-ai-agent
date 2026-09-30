"""The Python executor and the Stata block give the same GEO rows.

Added (2026-09-30, GEO section run). Set GLD_STATA_EXE to a Stata console
executable. Every column, code, name and label in here is invented. For
each case the Python executor gives the values, and the do-file asserts each
row from those values after it runs the rendered block. A readable block
also runs next to its compiled block on the same data. The test fails when
Stata and Python differ in one row.
"""
from __future__ import annotations

import copy
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_executor as executor  # noqa: E402
import template_adapter  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402
from test_template_adapter import render  # noqa: E402
from test_variable_executor import (  # noqa: E402
    TYPES, copy_proposal, fixed_proposal, name_recode, profile,
    retained_proposal,
)

NAN = float("nan")
PASSED = "GEO_PARITY_PASSED"


def data(**extra) -> dict:
    """Invented GEO-like columns: codes 1 to 3, the code 99 and a blank."""
    columns = {
        "Region": [1.0, 2.0, 3.0, 99.0, NAN, 2.0],
        "Urban_Rural": [1.0, 2.0, 1.0, NAN, 2.0, 1.0],
        "Region_name": ["Alpha", "", " ", "Beta", "Gämma", "Beta"],
    }
    columns.update(extra)
    return columns


def _literal(value) -> str:
    if isinstance(value, str):
        return '"' + value + '"'
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def setup_lines(columns: dict) -> list[str]:
    """Stata lines that make the columns exactly, row by row."""
    rows = len(next(iter(columns.values())))
    lines = ["clear", f"set obs {rows}"]
    for name, values in columns.items():
        text = TYPES.get(name) == "string"
        lines.append(f'gen strL {name} = ""' if text else f"gen byte {name} = .")
        for row, value in enumerate(values, start=1):
            if text and value != "":
                lines.append(f"replace {name} = {_literal(value)} in {row}")
            elif not text and not math.isnan(value):
                lines.append(f"replace {name} = {_literal(value)} in {row}")
    return lines


def assertion_lines(variable: str, values: list) -> list[str]:
    text = executor._target_kind(variable) == "string"
    lines = [f"confirm {'string' if text else 'numeric'} variable {variable}"]
    for row, value in enumerate(values, start=1):
        if value is None:
            lines.append(f'assert {variable} == "" in {row}' if text
                         else f"assert missing({variable}) in {row}")
        else:
            lines.append(f"assert {variable} == {_literal(value)} in {row}")
    return lines


def mapped_missing_code():
    proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gämma"))
    proposal["construction"]["mapping"].append(
        {"source_codes": [99], "target": "99 - Other", "evidence_refs": ["e1"]})
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


def declared_missing_copy():
    proposal = copy_proposal()
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


def declared_missing_recode():
    proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gämma"))
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


# (name, proposal, extra columns, whether the block must be readable)
CASES = [
    ("subnatid1 recode to text",
     lambda: geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gämma")),
     {}, True),
    ("subnatid1 lossless_string copy", copy_proposal, {}, True),
    ("urban recode 1 to 1 and 2 to 0", geo.urban_recode, {}, True),
    ("urban retained", retained_proposal,
     {"urban": [1.0, 0.0, NAN, 1.0, 0.0, 1.0]}, False),
    ("subnatidsurvey fixed value", fixed_proposal, {}, True),
    ("Region 99 declared missing in a copy", declared_missing_copy, {}, True),
    ("Region 99 declared missing in a recode", declared_missing_recode, {}, True),
    ("a mapped code that is declared missing", mapped_missing_code, {}, False),
    ("urban unresolved", lambda: unresolved("urban"), {}, False),
    ("Region_name identity copy",
     lambda: copy_proposal(column="Region_name", conversion="identity"), {}, True),
    ("Region_name lossless_string copy",
     lambda: copy_proposal(column="Region_name"), {}, True),
    ("Region_name recode", name_recode, {}, True),
]


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class GeoStataParityTests(unittest.TestCase):
    def run_stata(self, text: str, extra_files: dict[str, str] | None = None) -> str:
        with tempfile.TemporaryDirectory(prefix="gld-geo-parity-") as directory:
            folder = Path(directory)
            for name, body in (extra_files or {}).items():
                (folder / name).write_text(body, encoding="utf-8")
            dofile = folder / "parity.do"
            dofile.write_text(text, encoding="utf-8")
            subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                           cwd=folder, check=True, timeout=60, capture_output=True)
            log = folder / "parity.log"
            deadline = time.monotonic() + 30
            output = ""
            while time.monotonic() < deadline:
                if log.exists():
                    output = log.read_text(errors="replace")
                    if f"\n{PASSED}\n" in output or "end of do-file" in output:
                        break
                time.sleep(.1)
            return output

    def test_python_and_stata_give_the_same_rows(self):
        text = ["clear all", "set more off"]
        seen_readable = 0
        for name, build, extra, readable in CASES:
            proposal = build()
            variable = proposal["variable"]
            columns = data(**copy.deepcopy(extra))
            values = executor.execute_variable(
                proposal, columns, column_types=TYPES,
                categorical_profiles=profile(),
            ).result.after[variable]
            block = render(proposal, column_types=TYPES,
                           available_columns=set(columns))
            self.assertEqual(readable, "tempvar" not in block
                             and "Unresolved" not in block, name)
            text += [f"* case: {name}", *setup_lines(columns), block.rstrip("\n"),
                     *assertion_lines(variable, values)]
            if readable:
                seen_readable += 1
                with mock.patch.object(template_adapter, "_section_readable_lines",
                                       return_value=None):
                    compiled = render(proposal, column_types=TYPES,
                                      available_columns=set(columns))
                self.assertIn("tempvar", compiled, name)
                text += [f"* case: {name}, the compiled block",
                         # The template block defines its value label again.
                         f"drop {variable}", "label drop _all",
                         compiled.rstrip("\n"),
                         *assertion_lines(variable, values)]
        self.assertGreaterEqual(seen_readable, 8)

        # A numeric identity copy into the text subnatid1: Python refuses it,
        # and the compiled Stata block stops at its confirm line.
        refused = copy_proposal(conversion="identity")
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(refused, data(), column_types=TYPES)
        bad = render(refused, column_types=TYPES, available_columns=set(data()))
        self.assertIn("confirm string variable Region", bad)
        text += ["* case: a numeric identity copy into subnatid1",
                 *setup_lines(data()), "capture noisily do bad.do",
                 "assert _rc == 7", "capture confirm variable subnatid1",
                 "assert _rc == 111"]
        text.append(f'display "{PASSED}"')
        output = self.run_stata("\n".join(text) + "\n", {"bad.do": bad})
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])


if __name__ == "__main__":
    unittest.main()
