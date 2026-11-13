"""hsize, a count per household, built by code (build D2a).

Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all important"
(BUILD-PLAN.md section D, item 2: "hsize: a count per household"). Code
counts the person records with the same approved hhid, with no model call.
The member rule: every person record counts. VAR-hsize.md says "Household
size must equal the number of person records in each household", and
VAR-relationharm.md calls the people of code 6 "unrelated household
members", so relationharm leaves no one out. Each count is written by hand.
Every household, person, key and value is invented.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import code_built  # noqa: E402
import constructions  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_checker_layer import context, finding  # noqa: E402
from test_schema_catalog import base  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402

NAN = float("nan")


def count_proposal() -> dict:
    """The proposal that code writes for hsize (code_built.count_proposal),
    without a payload."""
    proposal = base("hsize")
    proposal["sources"] = []
    proposal["evidence"] = [code_built.code_evidence("gld_rule", "contract_hsize.json")]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "household_count",
        "key_variable": "hhid", "evidence_refs": ["e1"],
        "explanation": "Code counts the person records with the same approved hhid."}
    return proposal


# Five invented households: a has a head, a spouse and a domestic worker
# (relationharm 6), b has two people, c one, d four, e two of a pooled file
# in two quarters (the period part of the key), and one row has no hhid.
HHID = ["a-1", "a-1", "a-1", "b-1", "b-1", "c-1", "d-1", "d-1", "d-1", "d-1",
        "e-1", "e-2", ""]
RELATIONHARM = [1, 2, 6, 1, 3, 1, 1, 2, 3, 6, 1, 1, 1]
# hsize by hand: every person record counts, code 6 too; each household
# period is one household; the row with no hhid gets no hsize.
EXPECTED = [3, 3, 3, 2, 2, 1, 4, 4, 4, 4, 1, 1, None]


class TheMemberRuleTests(unittest.TestCase):
    def test_every_person_record_counts(self):
        self.assertEqual(EXPECTED, constructions.household_sizes(HHID))

    def test_relationharm_six_counts(self):
        # The other direction: a count that leaves out code 6 would give
        # household a 2 and household d 3. The rule gives 3 and 4.
        without = [len([1 for key, code in zip(HHID, RELATIONHARM)
                        if key == hhid and code != 6]) for hhid in HHID[:10]]
        self.assertEqual([2, 2, 2, 2, 2, 1, 3, 3, 3, 3], without)
        self.assertNotEqual(without, EXPECTED[:10])
        self.assertEqual([3, 3, 3], EXPECTED[:3])

    def test_the_key_compares_as_stata_does(self):
        # A number compares by value (1 and 1.0 are one household); a text
        # compares exactly; a text of spaces is a key; None, NaN and "" are
        # blank and get no hsize.
        self.assertEqual([2, 2, 1, 1, None, None, None, 1],
                         constructions.household_sizes(
                             [1, 1.0, "1", " ", None, NAN, "", "x"]))

    def test_the_policy_states_the_rule(self):
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        statement = next(item["statement"] for item in policies["hsize"]["requirements"]
                         if item["id"] == "count_by_code")
        self.assertIn("Every person record counts.", statement)
        self.assertIn("code 6 holds unrelated household members", statement)
        self.assertIn("A record with a blank hhid gets no hsize.", statement)
        self.assertEqual(["household_count"], policies["hsize"]["operations"])


class TheOperationTests(unittest.TestCase):
    def test_the_operation_is_code_only(self):
        operation = catalog.OPERATIONS["household_count"]
        self.assertEqual(("calculation_or_derivation", ("hsize",), True),
                         (operation.strategy, operation.variables, operation.code_only))
        self.assertNotIn("household_count", section_session.EXECUTABLE_OPERATIONS)
        schema = output_schema("hsize")
        shapes = schema["properties"]["construction"]["oneOf"]
        shape = next(item for item in shapes if item.get("properties", {}).get(
            "operation", {}).get("const") == "household_count")
        self.assertTrue(shape["x-code-only"])
        self.assertEqual({"const": "hhid"}, shape["properties"]["key_variable"])
        # The fill never sees it.
        shown = section_session.model_schema(schema)["properties"]["construction"]["oneOf"]
        self.assertNotIn(shape, shown)

    def test_the_proposal_validates(self):
        catalog.validate_proposal(count_proposal(), available_columns=set(),
                                  output_schema=output_schema("hsize"))

    def test_the_executor_counts_the_approved_hhid(self):
        result = executor.execute_variable(
            count_proposal(), {"relationharm_raw": RELATIONHARM},
            approved_columns={"hhid": HHID})
        self.assertEqual(EXPECTED, result.result.after["hsize"])
        summary = result.display["summary"]
        self.assertEqual("numbers", summary["form"])
        self.assertEqual([{"value": 1, "rows": 3}, {"value": 2, "rows": 2},
                          {"value": 3, "rows": 3}, {"value": 4, "rows": 4}],
                         summary["values"])
        self.assertEqual(1, summary["missing_rows"])

    def test_the_executor_needs_the_approved_hhid(self):
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "The approved hhid column is unavailable"):
            executor.execute_variable(count_proposal(),
                                      {"hhid": HHID, "relationharm_raw": RELATIONHARM})

    def test_more_than_twelve_sizes_use_the_bands(self):
        # 13 households of sizes 1 to 13: the bands of CARD-RULES.md.
        keys = [f"h{size}" for size in range(1, 14) for _person in range(size)]
        result = executor.execute_variable(count_proposal(), {"x": [0] * len(keys)},
                                           approved_columns={"hhid": keys})
        summary = result.display["summary"]
        self.assertIsNone(summary["values"])
        self.assertEqual(
            [("1", 1), ("2", 2), ("3", 3), ("4", 4), ("5", 5), ("6", 6), ("7-9", 24),
             ("10+", 46)],
            [(item["label"], item["rows"]) for item in summary["bands"]])
        self.assertEqual([("0 or below", 0)],
                         [(item["label"], item["rows"]) for item in summary["flags"]])


class TheCheckTests(unittest.TestCase):
    def check(self, values, **extras):
        after = {"hhid": HHID, "relationharm_raw": RELATIONHARM, "hsize": values}
        ctx = context(len(values), approved_columns=["hhid"], **extras)
        return checker_layer.check_result("hsize", {"relationharm_raw": RELATIONHARM},
                                          after, proposal=count_proposal(), context=ctx)

    def test_the_sizes_of_the_households(self):
        report = self.check(list(EXPECTED))
        found = finding(report, "household_size_consistency")
        self.assertEqual("pass", found["status"])
        sizes = found["metrics"]["sizes"]
        # Households a (3), b (2), c (1), d (4), e-1 (1) and e-2 (1); the
        # row with no hhid is no household.
        self.assertEqual(6, sizes["households"])
        self.assertEqual(
            [("1", 3, 3), ("2", 1, 2), ("3", 1, 3), ("4", 1, 4), ("5", 0, 0),
             ("6", 0, 0), ("7-9", 0, 0), ("10+", 0, 0)],
            [(item["band"], item["households"], item["people"])
             for item in sizes["bands"]])
        self.assertEqual(0, sizes["other_households"])

    def test_a_wrong_size_is_found(self):
        wrong = list(EXPECTED)
        wrong[0] = 2  # household a has two sizes
        found = finding(self.check(wrong), "household_size_consistency")
        # CHANGED (2026-10-27, check audit): review with the count; it was
        # "fail" (item CF-09, owner: "checks flag, never block").
        self.assertEqual(("review", 1), (found["status"],
                                       found["metrics"]["affected_households"]))
        self.assertEqual(1, found["metrics"]["sizes"]["other_households"])
        # The replay of an outside executor finds the row too.
        found = finding(self.check(wrong, outside_executor=True), "mapping")
        self.assertEqual(("fail", 1), (found["status"],
                                       found["metrics"]["affected_rows"]))
        found = finding(self.check(list(EXPECTED), outside_executor=True), "mapping")
        self.assertEqual(("pass", 0), (found["status"],
                                       found["metrics"]["affected_rows"]))


class TheCardTests(unittest.TestCase):
    def setUp(self):
        self.case = card_tests.VariableCardTests(
            "test_approve_saves_the_complete_result_scope")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_the_card_shows_the_households_by_size(self):
        keys = (["a", "a", "a", "b", "c"], [1, 2, 3, 1, 1])
        root = self.case.attempt(count_proposal(), approved={"hhid": keys[0]},
                                 keys=keys)
        lines = self.case.card(root)
        text = "\n".join(lines)
        self.assertIn("Demography (DEM) 2/6 - hsize", text)
        # CHANGED (2026-11-04, card spacing): the second LOGIC line wraps at
        # 72 columns, so "smaller households" is on a third line. The words
        # are the same. Owner, 2026-11-04: "Need more white space in that
        # card. Its all packed text."
        self.assertIn("LOGIC      household_count: hsize = the people with the same "
                      "approved hhid\n           every person record counts; a file "
                      "without the whole roster gives\n           smaller households",
                      text)
        self.assertRegex(text, r"\n +hhid +approved GLD +- +-\n")
        self.assertRegex(text, r"households by size +households +people")
        self.assertRegex(text, r"\n {13}1 +2 +2\n")
        self.assertRegex(text, r"\n {13}3 +1 +3\n")
        self.assertRegex(text, r"\n {13}households +3\n")
        self.assertIn("Ready for your decision", text)
        saved = json.loads((root / review.CHECKER_RECORD).read_text())
        sizes = next(item for item in saved["report"]["findings"]
                     if item["check"] == "household_size_consistency")["metrics"]["sizes"]
        self.assertEqual(3, sizes["households"])

    def test_the_count_of_two_sizes_shows_in_one_place(self):
        """Added (2026-10-28, one place for each count). The card showed the
        row "two sizes or no size" and the flag "two or more sizes in one
        household". The row counts more (two sizes, no size and a size
        outside the bands), so the row stays with the flag mark, and the
        flag line goes. Every count here is invented."""
        keys = (["a", "a", "a", "b", "c"], [1, 2, 3, 1, 1])
        root = self.case.attempt(count_proposal(), approved={"hhid": keys[0]},
                                 keys=keys)
        proposal, result, checker = review._display_records(root)

        def numbers(status, two, other):
            held = json.loads(json.dumps(checker))
            for item in held["report"]["findings"]:
                if item["check"] == "household_size_consistency":
                    item["status"] = status
                    item["metrics"]["affected_households"] = two
                    item["metrics"]["sizes"]["other_households"] = other
            for styled in (False, True):
                screen = plan_page.Screen(say=lambda _line: None)
                screen.styled = styled
                screen.marks = plan_page.theme.GLYPH_SETS["unicode" if styled else "plain"]
                yield styled, [re.sub(r"\x1b\[[0-9;]*m", "", line) for line in
                               review._variable_number_lines(screen, proposal, result,
                                                             checker=held, root=root)]

        for styled, lines in numbers("review", 2, 3):
            with self.subTest(styled=styled):
                text = "\n".join(lines)
                # (C) The flag line of the check is gone, and the row has
                # the flag mark, with its count in the column of the others.
                self.assertNotIn("two or more sizes in one household", text)
                row = next(line for line in lines if "two sizes or no size" in line)
                self.assertTrue(row.startswith("⚑ " if styled else "flag "), row)
                total = next(line for line in lines if line.strip().startswith("households")
                             and not line.strip().startswith("households by"))
                self.assertEqual(len(total), len(row))
                self.assertTrue(row.endswith("3"))
        for styled, lines in numbers("pass", 0, 1):
            with self.subTest(styled=styled, status="pass"):
                # (W) A household with no size and no review: the plain row
                # of before, and no flag.
                row = next(line for line in lines if "two sizes or no size" in line)
                self.assertTrue(row.startswith("  two sizes or no size"), row)
                self.assertNotIn("two or more sizes", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
