"""A value outside the GLD domain is a flag, and the age cap is 200.

Added (2026-10-02, domain flag, items 10 and 11 of the follow-up brief).
Owner, 2026-10-02, about the GHA age card: "This is over engineered. It
should just show me the numbers rather than deny the coding proposal."
Then: "Dont restrict the age!! Use 200 as the age cap".

The rules tested here:
- type_domain gives 'review' with its count for a value outside the range
  or the codes of the contract, and 'fail' only for a type fault (text in a
  number, a non-finite number).
- The card NUMBERS shows one flag line with the count and the range, never
  the value, and [a] is offered.
- The age cap is the maximum of the contract (200): 150 passes with no
  flag, 201 gives the review flag. The check reads the maximum from the
  contract.
- The policy, the contract, the output schema, the VAR page and the
  prompts say the same.

Every value, column and text in here is invented. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer as checks  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import card_conversation  # noqa: E402
import specialized_checks  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_checker_layer import finding, proposal, result  # noqa: E402
from test_schema_catalog import age_exact, base  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
FLAG = "outside the GLD range (0 to 200)"


def age_report(age):
    """The checker report of a copy of three invented ages."""
    values = [20, age, 0]
    p = proposal()
    return result("age", values, columns={p["sources"][0]["id"]: values}, p=p)


def flat(text):
    return " ".join(text.split())


def plan_screen():
    return plan_page.Screen(say=lambda _line: None)


class TheDomainCheckTests(unittest.TestCase):
    """Item 10: outside the domain is 'review'; a type fault is 'fail'."""

    def test_an_age_above_the_cap_is_a_review_with_its_count(self):
        report = age_report(201)
        domain = finding(report, "type_domain")
        self.assertEqual("review", report["status"])
        self.assertEqual("review", domain["status"])
        self.assertEqual((1, 1, {"min": 0, "max": 200}),
                         (domain["metrics"]["affected_rows"],
                          domain["metrics"]["range_rows"],
                          domain["metrics"]["range"]))
        self.assertNotIn("fail", {item["status"] for item in report["findings"]})

    def test_a_negative_age_and_a_fraction_from_five_are_reviews(self):
        for age, kind in ((-1, "range_rows"), (5.5, "whole_rows")):
            with self.subTest(age=age):
                report = age_report(age)
                domain = finding(report, "type_domain")
                self.assertEqual(("review", "review", 1),
                                 (report["status"], domain["status"],
                                  domain["metrics"][kind]))

    def test_a_type_fault_still_fails(self):
        # The other direction: the output column cannot store these values.
        for age in ("30", float("inf"), True):
            with self.subTest(age=age):
                report = age_report(age)
                domain = finding(report, "type_domain")
                self.assertEqual(("fail", "fail", 1),
                                 (report["status"], domain["status"],
                                  domain["metrics"]["type_rows"]))

    def test_a_code_outside_the_contract_is_a_review(self):
        report = result("marital", [1, 9, None])
        domain = finding(report, "type_domain")
        self.assertEqual(("review", 1), (domain["status"],
                                         domain["metrics"]["codes_rows"]))
        report = result("marital", [1, "single", None])
        self.assertEqual("fail", finding(report, "type_domain")["status"])

    def test_values_inside_the_domain_pass(self):
        for age in (0, 4.5, 121, 150, 200):
            with self.subTest(age=age):
                report = age_report(age)
                self.assertEqual("pass", report["status"],
                                 [item for item in report["findings"]
                                  if item["status"] != "pass"])
                self.assertEqual(0, finding(report, "type_domain")
                                 ["metrics"]["affected_rows"])


class TheAgeCapTests(unittest.TestCase):
    """Item 11: the age cap is 200, read from the contract."""

    def test_150_passes_and_201_is_flagged(self):
        self.assertEqual("pass", age_report(150)["status"])
        self.assertEqual("review", age_report(201)["status"])

    def test_the_check_reads_the_maximum_from_the_contract(self):
        real = checks.contract
        lower = json.loads(json.dumps(real("age")))
        lower["$defs"]["value"]["maximum"] = 150

        def invented(variable):
            return lower if variable == "age" else real(variable)

        with mock.patch.object(checks, "contract", invented), \
                mock.patch.object(specialized_checks, "contract", invented):
            inside = age_report(150)
            outside = age_report(151)
        self.assertEqual("pass", inside["status"])
        domain = finding(outside, "type_domain")
        self.assertEqual(("review", {"min": 0, "max": 150}),
                         (domain["status"], domain["metrics"]["range"]))
        self.assertIn("Ages over 150", finding(outside, "age_plausibility")["message"])
        # The source holds no age number in the check.
        source = (HERE.parent / "checker_layer.py").read_text(encoding="utf-8")
        body = source.split("def _type_domain", 1)[1].split("\ndef ", 1)[0]
        self.assertNotRegex(body, r"\b(120|200)\b")

    def test_the_contract_the_output_and_the_policy_say_200(self):
        contract = checks.contract("age")
        self.assertEqual((0, 200), (contract["$defs"]["value"]["minimum"],
                                    contract["$defs"]["value"]["maximum"]))
        self.assertEqual({"min": 0, "max": 200},
                         contract["x-gld"]["guidance_metadata_overrides"]
                         ["allowed_range"])
        output = json.loads((catalog.ROOT / "output schema" / "output_age.json")
                            .read_text(encoding="utf-8"))
        self.assertNotIn('"maximum": 120', json.dumps(output))
        self.assertIn('"maximum": 200', json.dumps(output))
        policy = json.loads((catalog.ROOT / "schema-policies.json")
                            .read_text(encoding="utf-8"))["age"]
        statement = {item["id"]: item["statement"]
                     for item in policy["requirements"]}["valid_age_range"]
        self.assertIn("between 0 and 200 inclusive", statement)
        self.assertIn("Use 200 as the age cap", statement)
        self.assertEqual(200, policy["literal_constraints"]["schema"]["maximum"])
        self.assertNotIn("between 0 and 120", json.dumps(contract))

    def test_the_page_says_the_same(self):
        page = (catalog.ROOT / "DEM" / "VAR-age.md").read_text(encoding="utf-8")
        self.assertIn("allowed_range:\n  min: 0\n  max: 200\n", page)
        checks_part = flat(page.split("## Consistency checks", 1)[1].split("##", 1)[0])
        self.assertIn("Keep age between 0 and 200 inclusive.", checks_part)
        self.assertIn("The official GLD manual rejects ages above 120", checks_part)
        self.assertRegex(page, r"\| 2026-10-02 \| 0\.6 +\| Set the age cap")

    def test_the_card_bands_end_at_the_cap(self):
        summary = executor.result_summary(
            "age", [-1.0, 0.0, 14.0, 15.0, 30.0, 31.0, 32.0, 33.0, 64.0, 65.0,
                    150.0, 200.0, 201.0])
        self.assertEqual(3, {item["label"]: item["rows"]
                             for item in summary["bands"]}["65+"])
        self.assertEqual({"below 0": 1, "above 200": 1},
                         {item["label"]: item["rows"] for item in summary["flags"]})
        # The saved form with the kind "outside" is read back; another kind
        # is still refused.
        problem = review.ProposalReviewError("bad summary")
        self.assertIsNone(review._check_numbers_summary(summary, "age", problem))
        summary["flags"][0]["kind"] = "invented"
        with self.assertRaises(review.ProposalReviewError):
            review._check_numbers_summary(summary, "age", problem)


class TheCardTests(unittest.TestCase):
    """Item 10: the card shows the count as a flag and offers [a]."""

    setUp = card_tests.VariableCardTests.setUp
    attempt = card_tests.VariableCardTests.attempt
    screen = staticmethod(card_tests.VariableCardTests.screen)

    def age_attempt(self, ages, name):
        before = {"raw_value": list(ages)}
        with mock.patch.dict(card_tests.TYPES, {"raw_value": "numeric"}):
            return self.attempt(age_exact(), name=name, before=before)

    def test_an_age_above_the_cap_gives_a_flag_and_a(self):
        # The full card of a checked attempt with five invented ages.
        root = self.age_attempt([20.0, 35.0, 201.0, 4.5, 40.0], "a-1")
        screen, lines = self.screen("a")
        decision = review.review_attempt(root, screen=screen)
        text = ESCAPE.sub("", "\n".join(lines))
        self.assertIn(f"{FLAG}: 1 person", text)
        self.assertEqual(1, text.count(FLAG))
        self.assertIn("[a] approve", text)
        self.assertIn("Ready for your decision", text)
        self.assertEqual("approve", decision.decision)
        approval = json.loads((root / review.APPROVAL_RECORD).read_text())
        self.assertEqual(("review", True), (approval["checker_status"],
                                            approval["review_acknowledged"]))
        # No respondent value in the flag line: the count and the range only.
        flag_line = next(line for line in text.splitlines() if FLAG in line)
        self.assertNotIn("201", flag_line)

    def test_the_bands_form_has_one_flag_line(self):
        # 13 invented ages give the bands form. The rows above the cap and
        # below 0 are table rows; the one flag line gives their count.
        ages = [-1.0, 1.0, 10.0, 16.0, 22.0, 30.0, 41.0, 47.0, 55.0, 63.0,
                70.0, 88.0, 201.0]
        p = proposal()
        report = result("age", ages, columns={p["sources"][0]["id"]: ages}, p=p)
        checker = {"status": report["status"], "report": report}
        summary = executor.result_summary("age", ages)
        lines = review._variable_number_lines(
            plan_screen(), base("age"),
            {"summary": summary,
             "diagnostics": {"out_of_scope_rows": 0, "scope_unknown_rows": 0,
                             "unmapped_rows": 0, "answered_anyway_rows": 0}},
            checker=checker)
        text = ESCAPE.sub("", "\n".join(lines))
        self.assertEqual("review", report["status"])
        self.assertIn(f"flag {FLAG}: 2 people", text)
        self.assertEqual(1, text.count(FLAG))
        self.assertRegex(text, r"\nabove 200 \(outside\) +1 ")
        self.assertRegex(text, r"\nbelow 0 \(outside\) +1 ")
        self.assertNotIn("(outside):", text)
        self.assertNotIn("FAIL", text)

    def test_a_short_result_gives_the_flag_too(self):
        root = self.age_attempt([20.0, 35.0, 201.0, -1.0, 40.0], "a-2")
        text = ESCAPE.sub("", "\n".join(card_tests.VariableCardTests.card(self, root)))
        self.assertIn(f"{FLAG}: 2 people", text)

    def test_an_age_inside_the_cap_gives_no_flag(self):
        root = self.age_attempt([20.0, 35.0, 150.0, 200.0, 0.0], "a-3")
        screen, lines = self.screen("k")
        review.review_attempt(root, screen=screen)
        text = ESCAPE.sub("", "\n".join(lines))
        self.assertNotIn("outside the GLD", text)
        self.assertIn("[a] approve", text)

    def test_a_text_age_is_still_refused(self):
        # The executor refuses a text column for an age copy before any
        # check. A text value that reaches the check fails type_domain, and
        # the verdict refuses [a].
        report = age_report("30")
        checker = {"status": report["status"], "report": report}
        lines: list[str] = []
        review._verdict(plan_page.Screen(say=lines.append), checker)
        text = "\n".join(lines)
        self.assertIn("Approval is unavailable", text)
        self.assertIn("type domain: Nonmissing results checked against the "
                      "variable contract.", text)

    def test_a_code_outside_the_contract_is_a_flag_mark(self):
        proposal_ = card_tests.copy_proposal("urban", "Urban_Rural", "identity")
        root = self.attempt(proposal_, name="a-5")
        screen, lines = self.screen("k")
        review.review_attempt(root, screen=screen)
        text = "\n".join(lines)
        self.assertIn(f"{screen.marks['flag']} Unexpected urban values: 2 rows", text)
        self.assertNotIn(f"{screen.marks['fail']} Unexpected urban values", text)
        self.assertIn("[a] approve", text)


class TheOtherRangeTests(unittest.TestCase):
    """Item 10 for the three range checks that repeat the contract range.

    Added (2026-10-02, domain flag, verifier round 3): interview_month
    (int_month 1 to 12), education_module_age (ed_mod_age 0 or more) and
    minimum_labor_age (minlaborage 0 or more) gave 'fail', so the card
    flagged a value and denied the proposal for the same row. Owner,
    2026-10-02: "It should just show me the numbers rather than deny the
    coding proposal." All values are invented.
    """

    CASES = (("int_month", "interview_month", [1, 13, 12, 6, 7]),
             ("int_month", "interview_month", [1, 0, 12, 6, 7]),
             ("ed_mod_age", "education_module_age", [-1, 6, 6, 6, 6]),
             ("minlaborage", "minimum_labor_age", [-1, 15, 15, 15, 15]))
    INSIDE = (("int_month", "interview_month", [1, 12, 12, 6, 7]),
              ("ed_mod_age", "education_module_age", [0, 6, 6, 6, 6]),
              ("minlaborage", "minimum_labor_age", [0, 15, 15, 15, 15]))

    def test_a_value_outside_the_range_is_a_review_with_its_count(self):
        for variable, check, values in self.CASES:
            with self.subTest(variable=variable, values=values):
                report = result(variable, values)
                self.assertEqual(("review", 1),
                                 (finding(report, check)["status"],
                                  finding(report, check)["metrics"]["affected_rows"]))
                self.assertEqual(("review", 1),
                                 (finding(report, "type_domain")["status"],
                                  finding(report, "type_domain")["metrics"]["range_rows"]))
                self.assertNotIn("fail", {item["status"]
                                          for item in report["findings"]})

    def test_values_inside_the_range_pass(self):
        # The other direction: a correct column gets no line.
        for variable, check, values in self.INSIDE:
            with self.subTest(variable=variable):
                report = result(variable, values)
                self.assertEqual(("pass", 0),
                                 (finding(report, check)["status"],
                                  finding(report, check)["metrics"]["affected_rows"]))
                self.assertEqual(0, finding(report, "type_domain")
                                 ["metrics"]["affected_rows"])

    def test_a_type_fault_still_fails(self):
        # The output column cannot store text or a non-finite number.
        for variable, _check, values in self.INSIDE:
            for fault in ("13", float("inf")):
                with self.subTest(variable=variable, fault=fault):
                    report = result(variable, [fault] + values[1:])
                    self.assertEqual(("fail", "fail", 1),
                                     (report["status"],
                                      finding(report, "type_domain")["status"],
                                      finding(report, "type_domain")
                                      ["metrics"]["type_rows"]))

    setUp = card_tests.VariableCardTests.setUp
    attempt = card_tests.VariableCardTests.attempt
    screen = staticmethod(card_tests.VariableCardTests.screen)

    def month_attempt(self, months, name):
        p = card_tests.copy_proposal("int_month", "raw_value", "identity")
        with mock.patch.dict(card_tests.TYPES, {"raw_value": "numeric"}):
            return self.attempt(p, name=name, before={"raw_value": list(months)})

    def test_a_month_of_13_gives_a_flag_and_a(self):
        # The verifier's case: the full card of an int_month copy.
        root = self.month_attempt([1.0, 13.0, 12.0, 6.0, 7.0], "m-1")
        screen, lines = self.screen("a")
        decision = review.review_attempt(root, screen=screen)
        text = ESCAPE.sub("", "\n".join(lines))
        self.assertIn("flag outside the GLD range (1 to 12): 1 person", text)
        self.assertNotIn("FAIL", text)
        self.assertNotIn("Approval is unavailable", text)
        self.assertIn("[a] approve", text)
        self.assertEqual("approve", decision.decision)
        approval = json.loads((root / review.APPROVAL_RECORD).read_text())
        self.assertEqual(("review", True), (approval["checker_status"],
                                            approval["review_acknowledged"]))

    def test_a_month_inside_the_range_gives_no_flag(self):
        root = self.month_attempt([1.0, 12.0, 12.0, 6.0, 7.0], "m-2")
        screen, lines = self.screen("k")
        review.review_attempt(root, screen=screen)
        text = ESCAPE.sub("", "\n".join(lines))
        self.assertNotIn("outside the GLD", text)
        self.assertNotIn("FAIL", text)
        self.assertIn("[a] approve", text)

    def test_a_text_month_is_still_refused(self):
        report = result("int_month", ["13", 12, 6])
        checker = {"status": report["status"], "report": report}
        lines: list[str] = []
        review._verdict(plan_page.Screen(say=lines.append), checker)
        self.assertIn("Approval is unavailable", "\n".join(lines))


class ThePromptTests(unittest.TestCase):
    """Item 10: the fill and the conversation propose the plain construction."""

    def test_the_fill_prompt_holds_the_rule(self):
        text = flat(section_session.FILL_PROMPT.read_text(encoding="utf-8"))
        self.assertIn("A value outside the GLD domain never makes a variable "
                      "unresolved.", text)
        self.assertIn("a copy of the age column", text)

    def test_the_conversation_prompt_holds_the_rule(self):
        text = flat(card_conversation.TALK_PROMPT.read_text(encoding="utf-8"))
        self.assertIn("A value outside the GLD domain never makes a variable "
                      "unresolved.", text)
        self.assertIn("the copy of the age column", text)

    def test_no_prompt_names_120(self):
        for path in (HERE.parent / "prompts").glob("*.md"):
            with self.subTest(prompt=path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"\b120\b")


if __name__ == "__main__":
    unittest.main()
