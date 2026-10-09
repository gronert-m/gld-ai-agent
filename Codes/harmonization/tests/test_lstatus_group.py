"""The lstatus group rule of every labor variable (2026-10-09).

Owner, 2026-10-09, on the industry_orig card of a survey: "if there are
outside lf or non employed w values we should just show that in the
numbers, not add a layer here that would block. Just flag that", and "Also
why is the universe all the prople? It should just be everyone in lstatus =
1". The answers: "Do-file blanks them", "All, also empstat" and "Push after
checks".

The GLD universe of each labor variable is one lstatus group: employed
(lstatus = 1), unemployed (2) or outside the labor force (3). One table in
checker_layer gives the members from the three universe checks. A variable
whose template block has no line "lstatus != k" (industry_orig, occup_orig,
unitwage) gets the line at the end of its slot, and Python applies the same
rule first.

The tests go in both directions. Every column, code, label and value in
here is invented. No model call and no network call happen. The Stata test
runs only when GLD_STATA_EXE names a Stata executable.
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

import checker_layer as checks  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import specialized_checks  # noqa: E402
import template_adapter  # noqa: E402
from test_run_stata_parity import unitwage_recode  # noqa: E402
from test_schema_catalog import age_exact, base, source  # noqa: E402
from test_template_adapter import render, render_batch  # noqa: E402

NAN = float("nan")
GROUP_CHECKS = ("employed_universe", "unemployment_duration_universe",
                "labor_status_universe")
# The invented people of the industry_orig tests: employed, employed,
# unemployed, outside the labor force and a blank lstatus. Each person
# gave an industry answer.
LSTATUS = [1.0, 1.0, 2.0, 3.0, NAN]
INDUSTRY = ["0111", "4711", "8610", "4711", "0111"]
TYPES = {"ind": "string", "lstatus": "numeric"}


def industry_copy(column: str = "ind") -> dict:
    """An invented copy of the text column ``column`` to industry_orig."""
    proposal = base("industry_orig")
    proposal["sources"] = [source(column)]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": column,
        "conversion": "lossless_string", "evidence_refs": ["e1"],
        "explanation": "Copy the invented industry column."}
    proposal["domain"] = {
        "selected_source_id": column, "preserve_original_codes": True,
        "zero_handling": {"treatment": "preserve_as_observed_code",
                          "evidence_refs": ["e1"],
                          "explanation": "Invented zero-code decision."}}
    return proposal


def number_copy(variable: str, column: str) -> dict:
    """An invented copy of the number column ``column``."""
    proposal = base(variable)
    proposal["sources"] = [source(column)]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": column,
        "conversion": "identity", "evidence_refs": ["e1"],
        "explanation": "Copy the invented column."}
    proposal["domain"] = {}
    return proposal


def table_members(*, active_only: bool) -> dict[str, str]:
    """The check of each variable of GROUPS that LSTATUS_GROUP_TABLE names."""
    found: dict[str, str] = {}
    for family, names in checks.GROUPS.items():
        for variable in names.split():
            if active_only:
                group = checks.lstatus_group(variable)
                if group is not None:
                    found[variable] = group[0]
                continue
            for check, _code, row_family, members in checks.LSTATUS_GROUP_TABLE:
                if row_family == family and (members is None or variable in members):
                    found[variable] = check
    return found


def handler_checks(variable: str) -> set[str]:
    """The universe checks that the handler of the family of one variable
    adds, with an lstatus column and a value for each person."""
    family = checks.REGISTRY[variable]["group"]
    if family in ("deferred", "automatic"):
        family = next(name for name, names in checks.GROUPS.items()
                      if variable in names.split())
    after = {variable: [1, 1, 1], "lstatus": [1, 2, 3]}
    run = checks.Run(variable, {}, after, {}, {})
    specialized_checks.HANDLERS[family](run)
    return {finding["check"] for finding in run.findings} & set(GROUP_CHECKS)


class TheTableTests(unittest.TestCase):
    def test_the_table_names_the_checks_of_the_handlers(self):
        # Both directions: each variable of a family gets the check of the
        # table from its handler, and a variable outside the table gets
        # none of the three checks.
        named = table_members(active_only=False)
        for family, names in checks.GROUPS.items():
            for variable in names.split():
                with self.subTest(variable=variable):
                    expected = {named[variable]} if variable in named else set()
                    self.assertEqual(expected, handler_checks(variable))

    def test_the_groups_of_the_active_variables(self):
        self.assertEqual({
            "empstat": "employed_universe", "ocusec": "employed_universe",
            "contract": "employed_universe", "underemployment": "employed_universe",
            "firmsize_l": "employed_universe", "firmsize_u": "employed_universe",
            "whours": "employed_universe", "wage_no_compen": "employed_universe",
            "unitwage": "employed_universe", "industry_orig": "employed_universe",
            "industrycat_isic": "employed_universe",
            "industrycat10": "employed_universe", "occup_orig": "employed_universe",
            "occup_isco": "employed_universe", "occup": "employed_universe",
            "unempldur_l": "unemployment_duration_universe",
            "unempldur_u": "unemployment_duration_universe",
            "potential_lf": "labor_status_universe",
            "nlfreason": "labor_status_universe"}, table_members(active_only=True))

    def test_lstatus_minlaborage_and_the_deferred_variables_have_no_group(self):
        for variable in ("lstatus", "minlaborage", "whours_2", "empstat_2",
                         "industry_orig_2", "t_hours_total", "njobs", "age",
                         "educat7", "industrycat4"):
            with self.subTest(variable=variable):
                self.assertIsNone(checks.lstatus_group(variable))
        # whours_2 calls the check, but the owner deferred it.
        self.assertEqual({"employed_universe"}, handler_checks("whours_2"))

    def test_the_code_of_a_template_line_is_the_code_of_the_group(self):
        for variable, entry in checks.REGISTRY.items():
            if entry["scope"] != "active":
                continue
            line = next((rule for rule in template_adapter.fixed_rules(variable)
                         if rule[0] == "ne" and rule[1] == "lstatus"), None)
            group = checks.lstatus_group(variable)
            if line is None:
                continue
            with self.subTest(variable=variable):
                self.assertIsNotNone(group)
                self.assertEqual(checks.LSTATUS_GROUP_CODES[group[0]], line[2])


class TheRuleTests(unittest.TestCase):
    def test_a_variable_with_no_template_line_gets_the_group_rule(self):
        for variable in ("industry_orig", "occup_orig", "unitwage"):
            with self.subTest(variable=variable):
                self.assertEqual((("ne", "lstatus", 1),),
                                 template_adapter.group_rules(variable))
                self.assertEqual(("ne", "lstatus", 1),
                                 template_adapter.lstatus_rule(variable))
                self.assertEqual(("ne", "lstatus", 1), review.group_rule(variable))
        # The group rule comes first, before the fixed line of the block.
        self.assertEqual((("ne", "lstatus", 1), ("missing", "wage_no_compen")),
                         template_adapter.final_rules("unitwage"))

    def test_a_variable_with_the_template_line_gets_no_second_rule(self):
        for variable, code in (("empstat", 1), ("whours", 1), ("unempldur_l", 2),
                               ("potential_lf", 3), ("nlfreason", 3)):
            with self.subTest(variable=variable):
                self.assertEqual((), template_adapter.group_rules(variable))
                self.assertEqual(1, list(template_adapter.final_rules(variable))
                                 .count(("ne", "lstatus", code)))
                self.assertEqual(("ne", "lstatus", code),
                                 template_adapter.lstatus_rule(variable))

    def test_another_variable_has_no_rule(self):
        for variable in ("age", "lstatus", "minlaborage", "educat7", "subnatid1"):
            with self.subTest(variable=variable):
                self.assertEqual((), template_adapter.group_rules(variable))
                self.assertIsNone(template_adapter.lstatus_rule(variable))


class TheDoFileTests(unittest.TestCase):
    def test_the_slot_of_industry_orig_ends_with_the_line_once(self):
        block = render(industry_copy(), column_types=TYPES,
                       available_columns={"ind"})
        line = 'replace industry_orig = "" if lstatus != 1'
        self.assertEqual(1, block.count(line))
        # The line comes after the construction and before the label line
        # of the block.
        self.assertLess(block.index("rename"), block.index(line))
        self.assertLess(block.index(line), block.index("label var industry_orig"))

    def test_a_number_gets_the_number_line(self):
        block = render(unitwage_recode(), column_types={"period": "numeric"},
                       available_columns={"period"})
        self.assertEqual(1, block.count("replace unitwage = . if lstatus != 1"))
        self.assertLess(block.index("replace unitwage = . if lstatus != 1"),
                        block.index("replace unitwage = . if mi(wage_no_compen)"))

    def test_a_block_with_the_template_line_keeps_one_line(self):
        block = render(number_copy("empstat", "status"),
                       column_types={"status": "numeric"},
                       available_columns={"status"})
        self.assertEqual(1, block.count("if lstatus != 1"))
        block = render(number_copy("unempldur_l", "months"),
                       column_types={"months": "numeric"},
                       available_columns={"months"})
        self.assertEqual(1, block.count("if lstatus != 2"))

    def test_another_block_gets_no_line(self):
        block = render(age_exact(), column_types={"raw_value": "numeric"},
                       available_columns={"raw_value"})
        self.assertNotIn("lstatus", block)

    def test_the_do_file_holds_the_line_once(self):
        dofile = render_batch([industry_copy()], column_types=TYPES,
                              available_columns={"ind"})
        self.assertEqual(1, dofile.count('replace industry_orig = "" if lstatus != 1'))
        # A block that the run does not render keeps the template text.
        self.assertNotIn('replace occup_orig = "" if lstatus != 1', dofile)


class TheExecutorTests(unittest.TestCase):
    def run_copy(self, approved):
        return executor.execute_variable(
            industry_copy(), {"ind": INDUSTRY}, column_types=TYPES,
            approved_columns=approved)

    def test_the_values_outside_employment_are_blank(self):
        run = self.run_copy({"lstatus": LSTATUS})
        self.assertEqual(["0111", "4711", None, None, None],
                         run.result.after["industry_orig"])
        self.assertEqual(3, run.display["out_of_scope_rows"])
        self.assertEqual(["ne", "lstatus", 1],
                         run.display["template_universe"]["rule"])
        self.assertEqual(3, run.display["template_universe"]["rows"])

    def test_inside_employment_the_values_stay(self):
        run = self.run_copy({"lstatus": [1.0] * 5})
        self.assertEqual(INDUSTRY, run.result.after["industry_orig"])
        self.assertEqual(0, run.display["out_of_scope_rows"])

    def test_a_pending_lstatus_keeps_the_values(self):
        run = self.run_copy({})
        self.assertEqual(INDUSTRY, run.result.after["industry_orig"])
        self.assertNotIn("template_universe", run.display)

    def test_another_variable_keeps_its_values(self):
        run = executor.execute_variable(
            age_exact(), {"raw_value": [30.0, 40.0, 50.0]},
            column_types={"raw_value": "numeric"},
            approved_columns={"lstatus": [1.0, 2.0, 3.0]})
        self.assertEqual([30.0, 40.0, 50.0], run.result.after["age"])
        self.assertNotIn("template_universe", run.display)


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class TheStataTests(unittest.TestCase):
    """The rendered industry_orig block gives the Python values in Stata."""

    def text(self, *, wrong=False):
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_geo_stata_parity import assertion_lines  # noqa: PLC0415

        approved = {} if wrong else {"lstatus": LSTATUS}
        values = executor.execute_variable(
            industry_copy(), {"ind": INDUSTRY}, column_types=TYPES,
            approved_columns=approved).result.after["industry_orig"]
        block = render(industry_copy(), column_types=TYPES, available_columns={"ind"})
        lines = ["clear all", "set more off",
                 *parity.setup_lines({"ind": INDUSTRY, "lstatus": LSTATUS}, TYPES),
                 block.rstrip("\n"), *assertion_lines("industry_orig", values),
                 f'display "{parity.PASSED}"']
        return "\n".join(lines) + "\n", values

    def test_python_and_stata_agree(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415

        text, values = self.text()
        self.assertEqual(["0111", "4711", None, None, None], values)
        output = parity.run_stata(text)
        self.assertIn(f"\n{parity.PASSED}\n", output, output[-6000:])

    def test_python_without_the_rule_fails_in_stata(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415

        text, values = self.text(wrong=True)
        self.assertEqual(INDUSTRY, values)
        output = parity.run_stata(text)
        self.assertNotIn(f"\n{parity.PASSED}\n", output)
        self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()
