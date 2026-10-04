"""The Python routes and the Stata block give the same rows (2026-10-04).

Set GLD_STATA_EXE to a Stata console executable. Every column, code and
value is invented (route_fixtures), with random rows from a fixed seed: the
educat7 routes of the mockup with number codes, the marital routes over two
text-coded columns, and the school routes with a universe and a printed
filter. For each case the Python executor gives the values, and the do-file
asserts each row after it runs the readable block, then the compiled block
of the same proposal. The test fails when Stata and Python differ in one
row.
"""
from __future__ import annotations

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
import route_fixtures as rf  # noqa: E402
import template_adapter  # noqa: E402
from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: E402
from test_template_adapter import render  # noqa: E402

PASSED = "ROUTE_PARITY_PASSED"
ROWS = 300

# (name, proposal, rows)
CASES = [
    ("educat7 routes of the mockup, number codes",
     lambda: rf.educat7_routes(), lambda: rf.educat7_rows(ROWS)),
    ("educat7 routes with the universe age >= 6",
     lambda: rf.educat7_routes(
         scope={"input": {"source_id": "age"}, "operator": "ge", "value": 6},
         sources=("e1", "e2", "e3", "age")),
     lambda: rf.educat7_rows(ROWS, seed=17)),
    ("marital routes over text-coded columns",
     rf.marital_text_routes, lambda: rf.marital_rows(ROWS)),
    ("school routes with a universe and a printed filter",
     rf.school_universe_routes, lambda: rf.school_rows(ROWS)),
    # Added (2026-10-04, addition D): the same routes with a chain from the
    # data. The chain source and the data steps do not change the block.
    ("educat7 routes with a chain from the data",
     rf.educat7_data_chain, lambda: rf.educat7_rows(ROWS, seed=23)),
]


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class CategoryRouteStataParityTests(unittest.TestCase):
    def run_stata(self, text: str) -> str:
        with tempfile.TemporaryDirectory(prefix="gld-route-parity-") as directory:
            folder = Path(directory)
            dofile = folder / "parity.do"
            dofile.write_text(text, encoding="utf-8")
            subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                           cwd=folder, check=True, timeout=120, capture_output=True)
            log = folder / "parity.log"
            deadline = time.monotonic() + 60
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
        counts = []
        for name, build, rows in CASES:
            proposal, columns = build(), rows()
            variable = proposal["variable"]
            execution = executor.execute_variable(proposal, columns,
                                                  column_types=rf.TYPES)
            values = execution.result.after[variable]
            counts.append(execution.display["route_counts"])
            block = render(proposal, column_types=rf.TYPES,
                           available_columns=set(columns))
            self.assertNotIn("tempvar", block, name)
            with mock.patch.object(template_adapter, "_category_route_lines",
                                   return_value=None):
                compiled = render(proposal, column_types=rf.TYPES,
                                  available_columns=set(columns))
            self.assertIn("tempvar", compiled, name)
            # Each case meets every outcome: an assigned route, a person whom
            # no route fits, and a blank result.
            self.assertTrue(any(value is not None for value in values), name)
            self.assertTrue(execution.display["no_true_route_rows"], name)
            text += [f"* case: {name}", *setup_lines(columns, rf.TYPES),
                     block.rstrip("\n"), *assertion_lines(variable, values),
                     f"* case: {name}, the compiled block",
                     f"drop {variable}", "label drop _all",
                     compiled.rstrip("\n"), *assertion_lines(variable, values)]
        text.append(f'display "{PASSED}"')
        output = self.run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        # The rows of every route of the mockup, so each route ran.
        self.assertTrue(all(item["count"] for item in counts[0]), counts[0])


if __name__ == "__main__":
    unittest.main()
