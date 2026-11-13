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

import copy
import json
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer as checks  # noqa: E402
import labor_fixtures as lf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import specialized_checks  # noqa: E402
import template_adapter  # noqa: E402
from test_checker_layer import context, finding  # noqa: E402
from test_labor_rules import profile  # noqa: E402
from test_lstatus_universe import (  # noqa: E402
    EMPLOYED, OUTSIDE_LF, UniverseCase, block, empstat_recode, facts,
    potential_lf_recode)
from test_run_stata_parity import unitwage_recode  # noqa: E402
from test_schema_catalog import age_exact, base, source  # noqa: E402
from test_template_adapter import (  # noqa: E402
    output_schema, render, render_batch, render_compiled,
)
from test_variable_card import pointer, write_json  # noqa: E402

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
            "nlfreason": "labor_status_universe",
            # CHANGED (2026-11-12, section 10): the 11 second-job variables
            # are active, and each one has the group of the employed
            # people, as its primary counterpart.
            "empstat_2": "employed_universe", "ocusec_2": "employed_universe",
            "whours_2": "employed_universe",
            "industry_orig_2": "employed_universe",
            "industrycat_isic_2": "employed_universe",
            "industrycat10_2": "employed_universe",
            "occup_orig_2": "employed_universe",
            "occup_isco_2": "employed_universe", "occup_2": "employed_universe",
            "wage_no_compen_2": "employed_universe",
            "unitwage_2": "employed_universe"}, table_members(active_only=True))

    def test_lstatus_minlaborage_and_the_deferred_variables_have_no_group(self):
        # CHANGED (2026-11-12, section 10): whours_2, empstat_2 and
        # industry_orig_2 left this list, because the owner restored them.
        # They have the group of the employed people now, and the automatic
        # industrycat4_2 has no group, as industrycat4.
        for variable in ("lstatus", "minlaborage", "t_hours_total", "njobs", "age",
                         "educat7", "industrycat4", "industrycat4_2"):
            with self.subTest(variable=variable):
                self.assertIsNone(checks.lstatus_group(variable))
        for variable in ("whours_2", "empstat_2", "industry_orig_2"):
            with self.subTest(restored=variable):
                self.assertEqual(("employed_universe", 1),
                                 checks.lstatus_group(variable))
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
        # of the block. CHANGED (2026-10-28, readable code): the plain form
        # ends its construction with the closing brace of the two forms of
        # the conversion, so the test finds that brace. It found the rename
        # of the compiled form before. The compiled form keeps the order.
        self.assertLess(block.rindex("\t}\n"), block.index(line))
        self.assertLess(block.index(line), block.index("label var industry_orig"))
        compiled = render_compiled(industry_copy(), column_types=TYPES,
                                   available_columns={"ind"})
        self.assertLess(compiled.index("rename"), compiled.index(line))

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

    def text(self, *, wrong=False, passed=True):
        """CHANGED (2026-10-28, readable code): ``passed`` False leaves out
        the last display line, so two forms can share one do-file."""
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_geo_stata_parity import assertion_lines  # noqa: PLC0415

        approved = {} if wrong else {"lstatus": LSTATUS}
        values = executor.execute_variable(
            industry_copy(), {"ind": INDUSTRY}, column_types=TYPES,
            approved_columns=approved).result.after["industry_orig"]
        block = render(industry_copy(), column_types=TYPES, available_columns={"ind"})
        lines = ["clear all", "set more off",
                 *parity.setup_lines({"ind": INDUSTRY, "lstatus": LSTATUS}, TYPES),
                 block.rstrip("\n"), *assertion_lines("industry_orig", values)]
        if passed:
            lines.append(f'display "{parity.PASSED}"')
        return "\n".join(lines) + "\n", values

    # CHANGED (2026-10-28, readable code): the do-file runs the plain block
    # and then the compiled block (_plain_lines patched to None). The other
    # direction runs each form alone.

    def test_python_and_stata_agree(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_template_adapter import form_texts  # noqa: PLC0415

        _text, values = self.text()
        self.assertEqual(["0111", "4711", None, None, None], values)
        forms = form_texts(lambda: self.text(passed=False)[0])
        self.assertEqual(2, len(forms))
        text = "".join(part for _form, part in forms) + f'display "{parity.PASSED}"\n'
        output = parity.run_stata(text)
        self.assertIn(f"\n{parity.PASSED}\n", output, output[-6000:])

    def test_python_without_the_rule_fails_in_stata(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_template_adapter import form_texts  # noqa: PLC0415

        _text, values = self.text(wrong=True)
        self.assertEqual(INDUSTRY, values)
        for form, text in form_texts(lambda: self.text(wrong=True)[0]):
            with self.subTest(form=form):
                output = parity.run_stata(text)
                self.assertNotIn(f"\n{parity.PASSED}\n", output)
                self.assertIn("assertion is false", output)


class GroupCardCase(UniverseCase):
    """Checked attempts with chosen column types and approved columns."""

    def group_attempt(self, proposal, columns, approved, types, *, name="a-1",
                      pins=None):
        variable = proposal["variable"]
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix()),
        })
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-09T12:00:00+00:00",
        })
        count = len(next(iter(columns.values())))
        before = {**columns, "hhid": [str(row) for row in range(count)],
                  "pid": [1] * count}
        types = {**types, "hhid": "string", "pid": "numeric"}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=types, categorical_profiles=profile(),
            approved_columns=approved)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before, available_columns=set(before),
            expected_survey_id=proposal["survey_id"], expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable), approved_dependencies={},
            questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": count},
                "approved_columns": sorted(approved),
            },
            executor=runtime_executor, column_types=types)
        self.values = runtime_executor.last_execution.result.after[variable]
        review.persist_checked_attempt(
            root, checked, execution_display=runtime_executor.last_execution.display,
            approved_inputs=pins)
        return root

    def industry_card(self, industry, lstatus=LSTATUS, **options):
        """The card of an industry_orig copy of the column s4aq41a3 (the
        column name of the mockup; the data is invented)."""
        approved = {} if lstatus is None else {"lstatus": lstatus}
        root = self.group_attempt(industry_copy(MOCKUP_COLUMN),
                                  {MOCKUP_COLUMN: industry}, approved,
                                  {MOCKUP_COLUMN: "string"}, **options)
        return root, self.card(root)


MOCKUP_COLUMN = "s4aq41a3"
# The flag of the mockup that the owner approved, with the 3 invented people
# of LSTATUS in place of 2,411.
FLAG = ["flag 3 people outside employment answered s4aq41a3",
        "     (lstatus is not 1 or is blank). The do-file sets",
        "     them to blank, as for the other job variables."]


class TheCardTests(GroupCardCase):
    def test_answers_outside_employment_are_counted_and_flagged(self):
        root, lines = self.industry_card(INDUSTRY)
        text = "\n".join(lines)
        # The universe is the employed. Two of the five invented people are
        # employed; the unemployed person, the person outside the labor
        # force and the person with a blank lstatus each answered.
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual(["2"], facts(lines, "people asked"))
        numbers = block(lines, "NUMBERS")
        self.assertIn(f"{review._NOT_ASKED}{3:>8,}", numbers)
        self.assertIn(f"  {review._ANSWERED_WORDS}{3:>14,}", numbers)
        # The flag follows the line, and it wraps at words under its text,
        # as in the mockup.
        start = numbers.index(f"  {review._ANSWERED_WORDS}{3:>14,}") + 1
        self.assertEqual(FLAG, numbers[start:start + 3])
        self.assertNotIn("...", text)
        # The flag never blocks [a]: the checker passes, so the card offers
        # [a] (the run tests show the key row).
        self.assertIn("Ready for your decision", text)
        self.assertNotIn("Approval is unavailable", text)
        self.assertIn(json.loads((root / review.CHECKER_RECORD).read_text())["status"],
                      ("pass", "review"))
        # The result and the do-file blank the three people.
        self.assertEqual(["0111", "4711", None, None, None], self.values)
        rendered = (root / review.RENDERED_BLOCK).read_text()
        self.assertEqual(1, rendered.count('replace industry_orig = "" if lstatus != 1'))
        result = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual({"rule": ["ne", "lstatus", 1], "rows": 3, "answered": 3},
                         result["diagnostics"]["template_universe"])
        checker = json.loads((root / review.CHECKER_RECORD).read_text())
        self.assertEqual("pass", next(item for item in checker["report"]["findings"]
                                      if item["check"] == "employed_universe")["status"])

    def test_answers_inside_employment_only_give_no_flag(self):
        industry = ["0111", "4711", "", "", ""]
        _root, lines = self.industry_card(industry)
        text = "\n".join(lines)
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual(["2"], facts(lines, "people asked"))
        numbers = block(lines, "NUMBERS")
        self.assertIn(f"{review._NOT_ASKED}{3:>8,}", numbers)
        self.assertIn(f"  {review._ANSWERED_WORDS}{0:>14,}", numbers)
        self.assertNotIn("outside employment answered", text)
        self.assertIn("Ready for your decision", text)

    def test_a_pending_lstatus_shows_the_pending_line(self):
        _root, lines = self.industry_card(INDUSTRY, lstatus=None)
        text = "\n".join(lines)
        self.assertEqual(["everyone", review.UNIVERSE_PENDING],
                         facts(lines, "universe") + [
                             line.strip() for line in block(lines, "NUMBERS")
                             if line.strip() == review.UNIVERSE_PENDING])
        self.assertEqual(["5"], facts(lines, "people asked"))
        self.assertNotIn("outside employment", text)
        self.assertEqual(INDUSTRY, self.values)

    def test_the_empstat_card_names_the_employed_with_the_same_codes(self):
        columns = {"look": [1.0, 2.0, 1.0, 2.0, 1.0]}
        root = self.group_attempt(empstat_recode(), columns, {"lstatus": LSTATUS},
                                  lf.TYPES)
        lines = self.card(root)
        text = "\n".join(lines)
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual(["2"], facts(lines, "people asked"))
        self.assertEqual([1, 4, None, None, None], self.values)
        numbers = block(lines, "NUMBERS")
        # The codes and labels of the contract do not change.
        self.assertTrue(any(line.startswith("1 Paid employee") for line in numbers),
                        numbers)
        self.assertTrue(any(line.startswith("4 Self-employed") for line in numbers),
                        numbers)
        flat = " ".join(text.split())
        self.assertIn("3 people outside employment answered look (lstatus is not 1 "
                      "or is blank). The do-file sets them to blank, as for the "
                      "other job variables.", flat)
        self.assertIn("Ready for your decision", text)

    def test_unempldur_l_and_potential_lf_get_their_own_words(self):
        columns = {"months": [3.0, 6.0, 12.0, 1.0, 2.0]}
        root = self.group_attempt(number_copy("unempldur_l", "months"), columns,
                                  {"lstatus": LSTATUS}, {"months": "numeric"})
        lines = self.card(root)
        flat = " ".join("\n".join(lines).split())
        self.assertEqual(["unemployed (lstatus = 2)"], facts(lines, "universe"))
        self.assertEqual(["1"], facts(lines, "people asked"))
        self.assertIn("4 people outside unemployment answered months (lstatus is "
                      "not 2 or is blank). The do-file sets them to blank.", flat)
        self.assertNotIn("other job variables", flat)
        self.assertEqual([None, None, 12.0, None, None], self.values)
        columns = {"look": [1.0, 2.0, 1.0, 2.0, 1.0]}
        root = self.group_attempt(potential_lf_recode(), columns,
                                  {"lstatus": LSTATUS, "age": [30.0] * 5,
                                   "minlaborage": [15.0] * 5}, lf.TYPES, name="a-2")
        lines = self.card(root)
        flat = " ".join("\n".join(lines).split())
        self.assertEqual([OUTSIDE_LF], facts(lines, "universe"))
        self.assertEqual(["1"], facts(lines, "people asked"))
        self.assertIn("4 people inside the labor force answered look (lstatus is "
                      "not 3 or is blank). The do-file sets them to blank.", flat)
        self.assertNotIn("other job variables", flat)

    def test_a_non_labor_variable_keeps_its_universe(self):
        root = self.group_attempt(age_exact(), {"raw_value": [30.0, 40.0, 50.0, 60.0, 70.0]},
                                  {"lstatus": LSTATUS}, {"raw_value": "numeric"})
        lines = self.card(root)
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertEqual(["5"], facts(lines, "people asked"))
        self.assertNotIn("outside employment", "\n".join(lines))

    def test_the_unmapped_flag_counts_the_people_asked_only(self):
        # The invented code 9 has no mapping row. One employed person and
        # one unemployed person have it.
        columns = {"look": [9.0, 2.0, 9.0, 2.0, 1.0]}
        root = self.group_attempt(empstat_recode(), columns, {"lstatus": LSTATUS},
                                  lf.TYPES)
        text = "\n".join(self.card(root))
        self.assertIn("Observed source code was not mapped: 1 row", text)
        result = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual(1, result["diagnostics"]["unmapped_rows"])
        # The other direction: with every person employed, both count.
        root = self.group_attempt(empstat_recode(), columns, {"lstatus": [1.0] * 5},
                                  lf.TYPES, name="a-2")
        self.assertIn("Observed source code was not mapped: 2 rows",
                      "\n".join(self.card(root)))


class TheRouteCardTests(GroupCardCase):
    def test_a_route_result_counts_the_routes_of_the_people_outside(self):
        from test_lstatus_universe import empstat_routes, empstat_rows  # noqa: PLC0415
        columns, approved, expected = empstat_rows()
        root = self.group_attempt(empstat_routes(), columns, approved, lf.TYPES)
        lines = self.card(root)
        self.assertEqual(expected, self.values)
        result = json.loads((root / review.RESULT_RECORD).read_text())
        # By hand: the unemployed person says 1 to J1 (route 1), the person
        # outside the labor force 2 and 2 (route 3), and the person with no
        # lstatus answers nothing.
        self.assertEqual({"rule": ["ne", "lstatus", 1], "rows": 3, "answered": 2},
                         result["diagnostics"]["template_universe"])
        # The route counts of the card are the people asked only.
        self.assertEqual([1, 1, 1], [item["rows"] for item in
                                     result["diagnostics"]["route_counts"]])
        flat = " ".join("\n".join(lines).split())
        self.assertIn("2 people outside employment answered look or avail "
                      "(lstatus is not 1 or is blank).", flat)


class TheCheckTests(unittest.TestCase):
    def test_a_value_outside_the_group_is_a_review_with_its_count(self):
        for variable, check, status in (
                ("whours", "employed_universe", [2]),
                ("unempldur_l", "unemployment_duration_universe", [1]),
                ("nlfreason", "labor_status_universe", [1])):
            with self.subTest(variable=variable):
                report = checks.check_result(
                    variable, {"raw_value": [1]},
                    {"raw_value": [1], variable: [1], "lstatus": status},
                    context=context(1))
                line = finding(report, check)
                self.assertEqual(("review", 1),
                                 (line["status"], line["metrics"]["affected_rows"]))

    def test_a_value_inside_the_group_passes(self):
        report = checks.check_result(
            "unempldur_l", {"raw_value": [1]},
            {"raw_value": [1], "unempldur_l": [1], "lstatus": [2]}, context=context(1))
        self.assertEqual("pass", finding(report, "unemployment_duration_universe")["status"])

    def test_no_lstatus_keeps_the_blocked_outcome(self):
        report = checks.check_result("whours", {"raw_value": [1]},
                                     {"raw_value": [1], "whours": [1]}, context=context(1))
        self.assertEqual("blocked", finding(report, "employed_universe")["status"])

    def test_a_value_that_is_not_a_number_still_fails_type_domain(self):
        report = checks.check_result(
            "unempldur_l", {"raw_value": ["x"]},
            {"raw_value": ["x"], "unempldur_l": ["x"], "lstatus": [2]},
            context=context(1))
        self.assertEqual("fail", finding(report, "type_domain")["status"])
        self.assertEqual("fail", report["status"])

    def test_the_review_line_shows_the_count_and_the_group_words(self):
        import plan_page  # noqa: PLC0415
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append, ask=lambda _prompt: None)
        checker = {"report": {"findings": [
            {"check": "employed_universe", "status": "review",
             "metrics": {"affected_rows": 2}},
            {"check": "unemployment_duration_universe", "status": "review",
             "metrics": {"affected_rows": 1}},
            {"check": "labor_status_universe", "status": "review",
             "metrics": {"affected_rows": 0}}]}}
        shown = review.check_flag_lines(screen, base("whours"), checker)
        flat = " ".join(" ".join(shown).split())
        self.assertIn("flag 2 people outside employment have a value (lstatus is not 1 "
                      "or is blank)", flat)
        self.assertIn("flag 1 person outside unemployment has a value (lstatus is not "
                      "2 or is blank)", flat)
        self.assertNotIn("inside the labor force", flat)

class TheWrapTests(unittest.TestCase):
    """No check line of a card is cut with "..." (owner rule since
    2026-10-08). The owner's photo of 2026-10-09 showed "X employed
    universe: Job variables must be missing outside confirmed employment,
    including unk..."."""

    MESSAGE = ("Job variables must be missing outside confirmed employment, "
               "including unknown labor status.")

    def screen(self):
        import plan_page  # noqa: PLC0415
        lines: list[str] = []
        return plan_page.Screen(say=lines.append, ask=lambda _prompt: None), lines

    def checker(self, status="fail", message=None):
        return {"status": status, "report": {"findings": [
            {"check": "employed_universe", "status": status,
             "message": message or self.MESSAGE * 2, "metrics": {}}]}}

    def test_a_long_fail_line_wraps_at_words(self):
        screen, _lines = self.screen()
        lines = review.blocking_lines(screen, self.checker())
        self.assertGreater(len(lines), 1)
        self.assertEqual("employed universe: " + self.MESSAGE * 2,
                         " ".join(" ".join(lines).split())[len(screen.marks["fail"]) + 1:])
        self.assertFalse(any("..." in line for line in lines), lines)
        indent = " " * (len(screen.marks["fail"]) + 1)
        self.assertTrue(all(line.startswith(indent) for line in lines[1:]), lines)

    def test_a_blocked_line_wraps_too_and_a_short_line_stays_one_line(self):
        screen, _lines = self.screen()
        lines = review.blocking_lines(screen, self.checker("blocked"))
        self.assertGreater(len(lines), 1)
        self.assertFalse(any("..." in line for line in lines), lines)
        short = review.blocking_lines(screen, self.checker(
            "blocked", "Required columns are unavailable."))
        self.assertEqual(1, len(short))

    def test_the_group_card_line_wraps(self):
        import code_cards  # noqa: PLC0415
        screen, _lines = self.screen()
        records = [("firmsize_l", None, None, None, self.checker())]
        lines = code_cards._group_blocking_lines(screen, records)
        self.assertGreater(len(lines), 1)
        self.assertIn("firmsize_l: employed universe:", lines[0])
        self.assertFalse(any("..." in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
