"""The rendered hhid and pid blocks give the Python rows (build B2, spec S2).

Added (2026-10-01, B2 new constructions). Spec S2: "The checks: pid is
unique; hhid is never blank; the members of one household share one hhid;
Stata gives the same rows as Python." Set GLD_STATA_EXE to a Stata console
executable. code_built.key_plan and key_proposals make the hhid and pid
proposals from an invented confirmed key, the Python executor gives the
rows, and the do-file asserts each row after it runs the rendered block of
the variable on the same data. Each block runs alone on the assembled
columns, as the card shows it (rendered-block.do).

The cases: numeric parts in the shape of the test survey (a diary, a
quarter and a member line, with a lost leading zero), a text part with a
blank, and assembled hhid and pid columns that the blocks keep as hhid_src
and pid_src (decision B2-D24). Every value is invented.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import proposal_executor as executor  # noqa: E402
from test_construction_stata_parity import setup_lines  # noqa: E402
from test_geo_stata_parity import assertion_lines  # noqa: E402
from test_keys import master  # noqa: E402
from test_run_stata_parity import PASSED, run_stata  # noqa: E402
from test_schema_catalog import base  # noqa: E402
from test_template_adapter import both_forms, form_texts, render  # noqa: E402

NAN = float("nan")

# (name, key, roles, columns, column types)
CASES = [
    ("numeric parts",
     ["DiaryID", "MemberNo", "QuarterNo"],
     {"DiaryID": "household", "MemberNo": "person line", "QuarterNo": "period"},
     {"DiaryID": [10001.0, 10001.0, 20002.0, 3.0, 3.0],
      "MemberNo": [1.0, 2.0, 1.0, 10.0, 1.0],
      "QuarterNo": [1.0, 1.0, 2.0, 4.0, 3.0]},
     {"DiaryID": "numeric", "MemberNo": "numeric", "QuarterNo": "numeric"}),
    ("a text part with a blank and a sampling unit",
     ["PSU", "HH", "LINE"],
     {"PSU": "sampling unit", "HH": "household", "LINE": "person line"},
     {"PSU": ["A7", "A7", "B12", ""], "HH": [3.0, 3.0, 41.0, 5.0],
      "LINE": [1.0, 2.0, 1.0, 1.0]},
     {"PSU": "string", "HH": "numeric", "LINE": "numeric"}),
    ("assembled hhid and pid kept as hhid_src and pid_src",
     ["hhid", "quarter", "pid"],
     {"hhid": "household", "quarter": "period", "pid": "person line"},
     {"hhid": [1.0, 1.0, 2.0, 12.0], "quarter": [1.0, 2.0, 1.0, 2.0],
      "pid": [1.0, 2.0, 1.0, 1.0]},
     {"hhid": "numeric", "quarter": "numeric", "pid": "numeric"}),
]


def proposals(key, roles, columns, types):
    """The code-built hhid and pid proposals of one invented key."""
    plan = code_built.key_plan([master(key, roles)], columns, types)
    assert isinstance(plan, code_built.KeyPlan), plan

    def frame(_payload, variable, section):
        proposal = base(variable)
        proposal["domain"] = {}
        return copy.deepcopy(proposal)

    with mock.patch.object(code_built, "proposal_frame", side_effect=frame):
        return code_built.key_proposals(plan, None, section="SUR", columns=set(columns))


def case_text(cases=CASES, *, wrong=False) -> list[str]:
    text = ["clear all", "set more off"]
    for name, key, roles, columns, types in cases:
        for variable, proposal in proposals(key, roles, columns, types).items():
            values = executor.execute_variable(
                proposal, columns, column_types=types).result.after[variable]
            if wrong:
                values = list(values)
                index = next(row for row, value in enumerate(values) if value)
                values[index] = values[index] + "X"
            # CHANGED (2026-11-04, rotation panel): the pid block of a
            # rotation panel ends with the check line of the record key, so
            # the render gets the time parts of the plan.
            plan = code_built.key_plan([master(key, roles)], columns, types)
            block = render(proposal, column_types=types, available_columns=set(columns),
                           household_period=list(plan.household_period)
                           if variable == "pid" else None)
            text += [f"* case: {name}, {variable}",
                     *setup_lines(columns, types), block.rstrip("\n"),
                     *assertion_lines(variable, values)]
            preserved = proposal["preserve_and_compare"]["preserved_names"]
            for item in preserved:
                text += assertion_lines(item["name"], columns[item["source_id"]])
    return text


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class KeysStataParityTests(unittest.TestCase):
    def test_python_and_stata_give_the_same_rows(self):
        # The Python rows, so the test proves real values and not blanks.
        found = proposals(*CASES[0][1:])
        # CHANGED (2026-11-04, rotation panel): pid leaves out the quarter
        # (the owner's rule of 2026-11-03). The invented diary 00003 is in
        # the quarters 3 and 4, so the file is a rotation panel, and pid and
        # the quarter identify a row. The values held the quarter:
        # "10001-1-01", "10001-1-02", "20002-2-01", "00003-4-10", "00003-3-01".
        self.assertEqual(["10001-01", "10001-02", "20002-01", "00003-10",
                          "00003-01"],
                         executor.execute_variable(found["pid"], CASES[0][3],
                                                   column_types=CASES[0][4])
                         .result.after["pid"])
        # CHANGED (2026-10-28, readable code): the plain form of the blocks
        # and then the compiled form (_plain_lines patched to None) when
        # the two texts differ. The keys are an operation, which has two
        # forms since the second step of the plain form, so both forms run.
        text = both_forms(case_text)
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_a_python_row_that_differs_fails_in_stata(self):
        for case in CASES:
            for form, text in form_texts(lambda: case_text([case], wrong=True)):
                with self.subTest(case=case[0], form=form):
                    text.append(f'display "{PASSED}"')
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()
