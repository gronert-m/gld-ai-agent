"""The pinned template blocks of the automatic variables give the Python rows.

Added (2026-10-01, B2 new constructions). Spec S4: "Code computes educat4
and educat5 from the approved educat7, industrycat4 from the approved
industrycat10, and occup_skill from the approved occup, with the recodes of
the official template". The B2 spec asks for a Python-Stata parity test for
S4. Set GLD_STATA_EXE to a Stata console executable.

Each do-file makes the parent column with each parent code, an unlisted
code and a blank, runs the block of the official template as it is, and
asserts each row from the Python values of the parsed formula. The parent
codes are invented rows; the blocks are the pinned template.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_cards  # noqa: E402
import constructions  # noqa: E402
import template_adapter  # noqa: E402
from test_construction_stata_parity import setup_lines  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402

NAN = float("nan")
PASSED = "RUN_PARITY_PASSED"
PARENT_ROWS = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 99.0, NAN]


def assertion_lines(variable: str, values: list) -> list[str]:
    lines = [f"confirm numeric variable {variable}"]
    for row, value in enumerate(values, start=1):
        lines.append(f"assert missing({variable}) in {row}" if value is None
                     else f"assert {variable} == {value} in {row}")
    return lines


def block_text(variable: str, *, wrong: bool = False) -> tuple[list[str], list]:
    parent = constructions.AUTOMATIC_PARENT[variable]
    record = template_adapter.automatic_derivatives()[variable]
    values = constructions.automatic_values(variable, PARENT_ROWS, record["formula"])
    if wrong:
        values = list(values)
        values[0] = (values[0] or 0) + 1
    text = ["clear all", "set more off",
            *setup_lines({parent: PARENT_ROWS}, {parent: "numeric"}),
            code_cards.template_block(variable).rstrip("\n"),
            *assertion_lines(variable, values)]
    return text, values


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class AutomaticStataParityTests(unittest.TestCase):
    def test_each_pinned_block_gives_the_python_rows(self):
        text = ["clear all", "set more off"]
        for variable in constructions.AUTOMATIC_PARENT:
            lines, values = block_text(variable)
            self.assertEqual(constructions.automatic_expected(variable, PARENT_ROWS),
                             values)
            text += [f"* case: {variable}", *lines[2:]]
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        # CHANGED (2026-11-12, section 10): 6 blocks. It was 4. The loop runs
        # the blocks of industrycat4_2 and occup_skill_2 in Stata too.
        self.assertEqual(6, len(constructions.AUTOMATIC_PARENT))
        self.assertEqual(6 * len(PARENT_ROWS), output.count(". assert "))

    def test_a_python_row_that_differs_fails_in_stata(self):
        for variable in constructions.AUTOMATIC_PARENT:
            with self.subTest(variable=variable):
                text, _values = block_text(variable, wrong=True)
                text.append(f'display "{PASSED}"')
                output = run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()
