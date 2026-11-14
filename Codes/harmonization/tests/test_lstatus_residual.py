"""lstatus 3 as the residual.

Added (2026-11-14, lstatus residual). The agent writes routes for 1 and 2
only. Code gives 3 to each person with no 1 or 2 and a known age of
minlaborage or more. Python, the checker replay and the do-file apply the
same rule. The six people are INVENTED.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import template_adapter  # noqa: E402
from test_schema_catalog import lstatus_routing  # noqa: E402

# INVENTED people: employed, unemployed, outside, blank answers, aged 12,
# blank age.
N = None
Q1 = [1, 2, 2, N, 1, 2]
Q2 = [1, 1, 2, N, 1, 2]
AGE = [30, 40, 50, 35, 12, N]
MINLABORAGE = [15] * 6
COLUMNS = {"q1": Q1, "q2": Q2}
APPROVED = {"age": AGE, "minlaborage": MINLABORAGE}
EXPECTED = [1, 2, 3, 3, None, None]


def _condition(q1, q2):
    return {"all": [{"input": {"question_id": "Q1"}, "operator": "eq", "value": q1},
                    {"input": {"question_id": "Q2"}, "operator": "eq", "value": q2}]}


def routes_one_and_two():
    """The proposal with a route for 1 and a route for 2 only."""
    proposal = lstatus_routing()
    second = copy.deepcopy(proposal["construction"]["routes"][0])
    second["when"] = _condition(2, 1)
    second["questionnaire_when"] = _condition(2, 1)
    second["assign"]["value"] = 2
    proposal["construction"]["routes"].append(second)
    return proposal


def with_always_three():
    """A saved proposal of before: route 3 with the condition "always"."""
    proposal = routes_one_and_two()
    third = copy.deepcopy(proposal["construction"]["routes"][0])
    third["when"] = {"always": True}
    third["questionnaire_when"] = {"always": True}
    third["assign"]["value"] = 3
    proposal["construction"]["routes"].append(third)
    return proposal


def run(proposal, approved=APPROVED):
    return executor.execute_lstatus(proposal, dict(COLUMNS),
                                    approved_columns=dict(approved))


def plain(lines):
    return [re.sub(r"\x1b\[[0-9;]*m", "", line) for line in lines]


class ResidualTests(unittest.TestCase):
    def test_the_frame_gives_3_to_the_people_of_labor_age_with_no_status(self):
        done = run(routes_one_and_two())
        self.assertEqual(EXPECTED, done.result.after["lstatus"])
        self.assertEqual(2, done.display["residual_rows"])
        # "No route fits" counts only the person with a blank age.
        self.assertEqual(1, done.display["no_true_route_rows"])
        self.assertEqual({"status": "applied", "rows_set_missing": 1},
                         done.display["labor_age_gate"])

    def test_no_value_changes_when_minlaborage_is_not_approved(self):
        done = run(routes_one_and_two(), {"age": AGE})
        self.assertEqual([1, 2, None, None, 1, None], done.result.after["lstatus"])
        self.assertEqual("pending_dependencies",
                         done.display["labor_age_gate"]["status"])
        self.assertNotIn("residual_rows", done.display)

    def test_a_saved_route_for_3_gives_the_same_values(self):
        done = run(with_always_three())
        self.assertEqual(EXPECTED, done.result.after["lstatus"])

    def test_the_checker_replay_applies_the_same_rules(self):
        values = [1, 2, None, None, 1, None]
        replay, _cleared, pending = checker_layer.apply_fixed_rules(
            "lstatus", values, template_adapter.final_rules("lstatus"),
            dict(APPROVED))
        self.assertEqual(EXPECTED, replay)
        self.assertEqual((), pending)

    def test_the_card_shows_the_residual_row_with_no_flag(self):
        proposal = routes_one_and_two()
        diagnostics = review._execution_diagnostics(run(proposal).display)
        table = "\n".join(plain(review._route_table(proposal, diagnostics)))
        self.assertRegex(table, r"outside the labor force \(no route 1 or 2,")
        self.assertRegex(table, r"age >= minlaborage\)")
        self.assertRegex(table, r"no route fits\s+\. missing\s+1")
        self.assertNotIn("flag", table)
        said: list[str] = []
        screen = plan_page.Screen(say=said.append, ask=lambda *_: "")
        logic = "\n".join(plain(review._logic_lines(
            screen, proposal["construction"], proposal)))
        self.assertIn("no 1 or 2, and the age is minlaborage or more", logic)
        self.assertIn("missing(lstatus) & age >= minlaborage & !missing(age)",
                      logic)

    # Added (2026-11-14, residual outside the universe). The printed universe
    # is narrower than the labor age. The residual gives 3 to two people
    # outside the universe, so the counts must add up without them as blank.
    def test_the_counts_add_up_when_the_universe_is_narrower(self):
        import test_lstatus_fix as fix
        proposal = fix.with_age_scope(fix.routed_proposal(), 20)
        proposal["status"] = "proposed"
        # INVENTED people: three in the universe, two of 17 and 16 outside it.
        ages = [30, 40, 50, 17, 16]
        lines, _report, decision, run = fix.TheCardTests(
            "test_skip_names_the_variable").card(
            proposal, {"q1": [1, 2, 2, 1, 2], "q2": [1, 1, 2, 1, 2],
                       "agecol": ages},
            {"age": ages, "minlaborage": [15] * 5}, "a")
        self.assertEqual([1, 3, 3, 3, 3], run.result.after["lstatus"])
        self.assertEqual(2, run.display["residual_outside_rows"])
        card = "\n".join(plain(lines))
        self.assertNotIn("do not add up", card)
        self.assertRegex(card, r"Outside the labor force\s+4\s+80\.0%")
        self.assertRegex(card, r"outside the universe \(agecol < 20 or blank\)"
                               r"\s+\. missing\s+0")
        self.assertRegex(card, r"not asked \(outside the universe\)\s+2")
        # The two review flags stay (they inform and block nothing).
        self.assertIn("2 people outside the universe have a value", card)
        self.assertIn("confirmed work, but the status is not employed", card)
        self.assertEqual("approve", getattr(decision, "decision", decision))


def stata_text() -> tuple[list[str], list]:
    """The do-file of the proposal with routes 1 and 2, and its Python rows."""
    from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: PLC0415
    from test_template_adapter import render  # noqa: PLC0415

    proposal = routes_one_and_two()
    values = run(proposal).result.after["lstatus"]
    # setup_lines writes a blank number from NaN.
    columns = {name: [float("nan") if value is None else value for value in values]
               for name, values in {**COLUMNS, **APPROVED}.items()}
    types = {name: "numeric" for name in columns}
    block = render(proposal, column_types=types,
                   available_columns=set(COLUMNS) | {"age"}, labor_age_rule=True)
    return (["clear all", "set more off", *setup_lines(columns, types),
             block.rstrip("\n"), *assertion_lines("lstatus", values)], values)


class StataTextTests(unittest.TestCase):
    def test_the_block_has_the_residual_line_before_the_blank_age_line(self):
        text, _values = stata_text()
        lines = [line.strip() for line in "\n".join(text).splitlines()]
        residual = ("replace lstatus = 3 if missing(lstatus) & age >= "
                    "minlaborage & !missing(age)")
        self.assertIn(residual, lines)
        self.assertLess(lines.index(residual),
                        lines.index("replace lstatus = . if missing(age)"))


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class StataTests(unittest.TestCase):
    def test_python_and_stata_give_the_same_rows(self):
        from test_run_stata_parity import PASSED, run_stata  # noqa: PLC0415

        text, values = stata_text()
        self.assertEqual(EXPECTED, values)
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])


if __name__ == "__main__":
    unittest.main()
