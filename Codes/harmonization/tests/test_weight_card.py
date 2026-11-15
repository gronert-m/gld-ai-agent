"""The weight card (build B2, spec S5).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S5: "NUMBERS for weight and weight_q:
positive, zero and blank rows; below 0 flagged as impossible; the sum of the
weights for the whole file and, for a file that pools periods, for each
period, each next to the WDI total population with the ratio. A blank weight
is not an error by itself." "When benchmarks.json has no population, the card
says so." Owner: "Yes lets add that population" and "Yes agree with the sum
for each period".

Every weight, period, population and value in here is invented. The run
test uses the invented survey of the whole run (run_fixtures.py), whose
assembled weight column holds 1.25, 1.50, 0.75 and 2.0, with an invented
quarter column, an invented unique-id-findings.json (the period part is the
quarter, decision B2-D32) and an invented benchmarks.json fixture. One
scripted runner answers every session, so no model call and no network
call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import specialized_checks  # noqa: E402
from test_arithmetic import (ArithmeticCardCase, arithmetic_proposal, col,
                             num)  # noqa: E402
from test_checker_layer import handler_result  # noqa: E402
from test_keys import KEY, ROLES, KeysRunCase, master  # noqa: E402
from test_schema_catalog import base  # noqa: E402

NAN = float("nan")


def finding(result, check):
    return next(item for item in result["findings"] if item["check"] == check)


class TheWeightSummaryTests(unittest.TestCase):
    def test_the_weights_form_counts_and_sums(self):
        summary = executor.result_summary("weight", [2.5, 0, -1, math.inf, None, NAN, 1.5])
        self.assertEqual({"form": "weights", "total_rows": 7, "positive_rows": 2,
                          "zero_rows": 1, "below_zero_rows": 2, "missing_rows": 2,
                          "weight_sum": 3.0}, summary)
        # weight_q has the same form.
        self.assertEqual("weights", executor.result_summary("weight_q", [1.0])["form"])
        # CHANGED (2026-10-01, B2 new constructions, stage 3): another number
        # has the numbers form of spec S6, not the counts form. Owner: "Yes,
        # move the whole number card to B2." It was "counts" for age. A text
        # keeps the counts form.
        self.assertEqual("numbers", executor.result_summary("age", [1.0])["form"])
        self.assertEqual("counts", executor.result_summary("hhid", ["1"])["form"])

    def test_the_saved_form_is_checked(self):
        proposal = base("weight")
        good = executor.result_summary("weight", [2.5, 0, None])
        review._check_variable_summary(good, "weight", proposal)
        broken = {**good, "zero_rows": 2}
        with self.assertRaises(review.ProposalReviewError):
            review._check_variable_summary(broken, "weight", proposal)
        with self.assertRaises(review.ProposalReviewError):
            review._check_variable_summary({**good, "weight_sum": math.inf},
                                           "weight", proposal)
        # The other direction: a counts form for weight, and a weights form
        # for another variable, are refused.
        with self.assertRaises(review.ProposalReviewError):
            review._check_variable_summary(executor.result_summary("age", [1.0]),
                                           "weight", proposal)
        with self.assertRaises(review.ProposalReviewError):
            review._check_variable_summary(good, "age", base("age"))


class TheWeightCheckTests(unittest.TestCase):
    def test_below_zero_and_zero_are_review_lines(self):
        result = handler_result("weight", "weight", {"weight": [2.0, 0.0, None, 1.0]})
        self.assertEqual("pass", finding(result, "weight_positive")["status"])
        self.assertEqual(("review", 1), (finding(result, "weight_zero")["status"],
                                         finding(result, "weight_zero")["metrics"]
                                         ["affected_rows"]))
        result = handler_result("weight", "weight", {"weight": [2.0, -0.5, None, 1.0]})
        # CHANGED (2026-10-02, lighter checks): the name said "below zero
        # fails". weight_positive is a plausibility check, so a weight below
        # 0 gives 'review' with its count, never 'fail'. Owner, 2026-10-02:
        # "It should just show me the numbers rather than deny the coding
        # proposal."
        self.assertEqual(("review", 1), (finding(result, "weight_positive")["status"],
                                       finding(result, "weight_positive")["metrics"]
                                       ["affected_rows"]))
        self.assertEqual("pass", finding(result, "weight_zero")["status"])

    def test_a_blank_weight_is_not_flagged(self):
        result = handler_result("weight", "weight", {"weight": [None, NAN, 3.0, 1.0]})
        for check in ("weight_positive", "weight_zero"):
            self.assertEqual("pass", finding(result, check)["status"], check)

    def test_the_sum_of_each_period(self):
        after = {"weight": [1.25, 1.5, 0.75, 2.0], "quarter": [1, 2, 1, 2]}
        result = handler_result("weight", "weight", after,
                                ctx={"period_keys": ["quarter"]})
        metrics = finding(result, "weight_summary")["metrics"]
        self.assertEqual(5.5, metrics["sum"])
        self.assertEqual({"period": "quarter", "period_count": 2,
                          "sums": [{"code": 1, "sum": 2.0}, {"code": 2, "sum": 3.5}]},
                         metrics["periods"])
        # The other direction: one period value, no period key, and more
        # than 12 periods give no sum per period.
        one = handler_result("weight", "weight", {**after, "quarter": [1] * 4},
                             ctx={"period_keys": ["quarter"]})
        self.assertNotIn("periods", finding(one, "weight_summary")["metrics"])
        none = handler_result("weight", "weight", after, ctx={"period_keys": []})
        self.assertNotIn("periods", finding(none, "weight_summary")["metrics"])
        many = handler_result("weight", "weight",
                              {"weight": [1.0] * 13, "week": list(range(13))},
                              ctx={"period_keys": ["week"]})
        periods = finding(many, "weight_summary")["metrics"]["periods"]
        self.assertEqual({"period": "week", "period_count": 13}, periods)
        self.assertEqual(12, specialized_checks.WEIGHT_PERIOD_LIMIT)


def weight_retained():
    """The invented assembled weight, kept as the GLD weight."""
    proposal = base("weight")
    proposal["sources"] = [{"id": "weight", "kind": "raw_answer", "missing_codes": []}]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": "weight",
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "verified_gld_variable_retained", "source_id": "weight",
        "alignment": {name: {"evidence_refs": ["e1"], "finding": "Aligned."}
                      for name in ("definition", "universe", "reference_period",
                                   "codes_and_units")},
        "evidence_refs": ["e1"],
        "explanation": "The invented data holds the person weight.",
    }
    return proposal


class WeightRunCase(KeysRunCase):
    """The invented survey with a confirmed key. It holds no test."""

    def setUp(self):
        super().setUp()
        self.findings(master(KEY, ROLES))

    def run_card(self, proposal=None):
        script = rf.RunScript()
        script.find_columns["weight"] = ["weight"]
        script.proposals["weight"] = lambda opening: proposal or weight_retained()
        # The constants card, countrycode, the keys card (2 answers), wave,
        # int_year, int_month, the weight card, weight_q and survey.
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because
        # [a] approves a review result at once. The spec: "The "Type
        # reviewed" prompt goes away."
        ask, lines, held = self.answers("k", "k", "k", "k", "k", "k",
                                        "a", "k", "k")
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        start = next(index for index, line in enumerate(lines)
                     if line.endswith(" - weight"))
        end = next(index for index, line in enumerate(lines)
                   if line.startswith("weight >"))
        return "\n".join(lines[start:end]), "\n".join(lines)


def numbers_block(card: str) -> str:
    """The NUMBERS block of a card: the text after its label, up to the
    first line that does not start with a space (the next block label or a
    rule).

    Added (2026-10-01, B4b item 15): the tests split the card at "CHECKER",
    and the card has no CHECKER block now. Owner, 2026-10-01: "Can we also
    remove the checker in the output? we dont need that"."""
    head, *rest = card.split("NUMBERS", 1)[1].split("\n")
    kept = [head]
    for line in rest:
        if not line.startswith(" "):
            break
        kept.append(line)
    return "\n".join(kept) + "\n"


class TheWeightCardTests(WeightRunCase):
    """The weight card in a SUR run of the invented survey."""

    def test_the_card_without_a_population_says_so(self):
        card, text = self.run_card()
        numbers = numbers_block(card)
        self.assertRegex(numbers, r"positive +4  100\.0%")
        # CHANGED (2026-11-14, text weight): a weight of 0 or less becomes
        # missing, so the rows "zero" and "below 0 (impossible)" give way to
        # one row. The owner's decision of 2026-11-13.
        self.assertRegex(numbers, r"0 or less, set to missing +0    0\.0%")
        self.assertNotIn("zero ", numbers)
        self.assertRegex(numbers, r"Blank +0    0\.0%")
        self.assertRegex(numbers, r"sum of weights \(whole file\) +5\.50\n")
        self.assertIn(review.POPULATION_MISSING, numbers)
        self.assertRegex(numbers, r"quarter 1 +2\.00\n")
        self.assertRegex(numbers, r"quarter 2 +3\.50\n")
        self.assertNotIn("ratio", numbers)
        self.assertNotIn("below 0 (impossible): ", numbers)
        self.assertIn("weight approved", text)

    def test_the_card_with_a_population_gives_the_ratios(self):
        (self.work / "benchmarks.json").parent.mkdir(parents=True, exist_ok=True)
        (self.work / "benchmarks.json").write_text(json.dumps({
            "survey": "TST_2024_LFS", "country": "TST", "year": 2024,
            "sources": {"wdi": {"url": "fixture", "values": {
                "SP.POP.TOTL": 2.75, "SL.UEM.TOTL.ZS": 11.0}}}}), encoding="utf-8")
        card, _text = self.run_card()
        numbers = numbers_block(card)
        self.assertRegex(numbers, r"sum of weights \(whole file\) +5\.50   ratio 2\.00")
        self.assertRegex(numbers, r"WDI total population 2024 +2\.75\n")
        self.assertRegex(numbers, r"quarter 1 +2\.00   ratio 0\.73")
        self.assertRegex(numbers, r"quarter 2 +3\.50   ratio 1\.27")
        self.assertNotIn(review.POPULATION_MISSING, numbers)
        # CHANGED (2026-10-01, B4b item 16): one more assertion; the lines of
        # before stay. Owner, 2026-10-01: "any other result shows the ratios,
        # and the agent reasons." On the invented sums (whole file 5.50,
        # quarters 2.00 and 3.50, total population 2.75) no sum is within 10%
        # of the population, so the verdict is "other" and the card ends on
        # its rule line.
        self.assertIn("rule: no sum is within 10% of a population. The agent "
                      "reasons; see the ratios.", " ".join(numbers.split()))



class TheBelowZeroWeightTests(WeightRunCase):
    """The other direction: an invented weight below 0 flags the card.

    CHANGED (2026-10-02, lighter checks): the card kept no [a] for a weight
    below 0. weight_positive is a review with its count now, so the card
    shows the count with a flag mark and [a] approves it. Owner, 2026-10-02:
    "It should just show me the numbers rather than deny the coding
    proposal." The answers lose the "k" after the refused [a], and the test
    asserts the approval in place of the refusal."""

    extra = {"weight": [1.25, -1.5, 0.75, 2.0]}

    def test_a_weight_below_zero_is_flagged_and_can_be_approved(self):
        script = rf.RunScript()
        script.find_columns["weight"] = ["weight"]
        script.proposals["weight"] = lambda opening: weight_retained()
        ask, lines, held = self.answers("k", "k", "k", "k", "k", "k", "a", "k",
                                        "k")
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # CHANGED (2026-11-14, text weight): the weight below 0 becomes
        # missing and counts in the row "0 or less, set to missing". That
        # row has no flag line. The owner's decisions of 2026-11-13.
        self.assertRegex(text, r"0 or less, set to missing +1   25\.0%")
        self.assertNotIn("below 0 (impossible)", text)
        self.assertNotIn("flag 0 or less", text)
        self.assertNotIn("1 rows", text)
        self.assertNotIn("weight positive", text)
        self.assertNotIn("A fail result cannot be approved.", text)
        self.assertNotIn("weight skipped for now", text)
        self.assertIn("weight approved", text)


class TheArithmeticWeightContextTests(WeightRunCase):
    """Formula inputs retain raw-weight evidence only when unambiguous."""

    def context(self, variable, formula):
        before = {"weight": [1.25, 1.5, 0.75, 2.0],
                  "adjustment": [1.0, 1.0, 2.0, 2.0]}
        shared = {"columns": [{"variable": name, "storage_type": "double"}
                              for name in before]}
        return section_run._b2_context(
            self.survey, variable, before, shared,
            proposal=arithmetic_proposal(variable, formula))

    def test_repeated_formula_source_keeps_its_raw_facts(self):
        for variable in ("weight", "weight_q"):
            with self.subTest(variable=variable):
                context = self.context(variable, {"add": [
                    col("weight"), {"divide": [col("weight"), num(1000)]}]})
                facts = context["weight_rule"]
                self.assertEqual("weight", facts["source"])
                self.assertEqual("no_population", facts["verdict"])

    def test_multiple_formula_sources_do_not_pick_one(self):
        for variable in ("weight", "weight_q"):
            with self.subTest(variable=variable):
                context = self.context(variable, {"multiply": [
                    col("weight"), col("adjustment")]})
                self.assertNotIn("weight_rule", context)

    def test_the_card_and_saved_checker_do_not_approve_a_scale_from_ratios(self):
        (self.work / "benchmarks.json").write_text(json.dumps({
            "survey": "TST_2024_LFS", "country": "TST", "year": 2024,
            "sources": {"wdi": {"url": "fixture", "values": {
                "SP.POP.TOTL": 5.5}}}}), encoding="utf-8")
        proposal = arithmetic_proposal("weight", {
            "multiply": [col("weight", "thousands of persons"), num(1000)]})
        proposal["preserve_and_compare"] = {
            "provided_source_ids": ["weight"],
            "preserved_names": [{"source_id": "weight", "name": "weight_provided"}],
            "comparison": "requested", "reason": "Keep the original scale for comparison."}
        card, text = self.run_card(proposal)
        flat = " ".join(card.split())
        self.assertIn("rule: arithmetic adjustment.", flat)
        self.assertIn("matching population ratios do not validate the adjustment", flat)
        self.assertNotIn("weight_q stays missing", flat)
        self.assertRegex(numbers_block(card), r"sum of weights \(whole file\) +5,500")
        self.assertIn("weight approved", text)
        checker = json.loads((self.attempt("weight") / "checker.json").read_text())
        rule = finding(checker["report"], "weight_rule")
        self.assertEqual("review", rule["status"])
        self.assertEqual("arithmetic", rule["metrics"]["operation"])
        self.assertEqual("annual", rule["metrics"]["verdict"])
        self.assertEqual("weight", rule["metrics"]["source"])


class TheArithmeticWeightCardTests(ArithmeticCardCase):
    """Saved arithmetic results show formula and every nonzero blank reason."""

    def test_weight_cards_show_the_arithmetic_blank_and_zero_rules(self):
        formula = {"divide": [{"add": [col("wgt"), col("adj", rule="zero")]},
                              col("divisor")]}
        before = {"wgt": [10, 10, None, 99, 10, None, 10],
                  "adj": [None, 2, None, 1, 0, 1, 0],
                  "divisor": [2, 0, None, 2, None, 2, 2]}
        for variable in ("weight", "weight_q"):
            with self.subTest(variable=variable):
                proposal = arithmetic_proposal(variable, formula, missing={"wgt": [99]})
                root = self.arithmetic_attempt(proposal, before, {}, name=variable)
                card = self.text(root)
                flat = " ".join(card.split())
                numbers = numbers_block(card)
                self.assertIn("arithmetic", flat)
                self.assertIn(f"formula: {variable} = (wgt (units) + adj (units)) / "
                              "divisor (units)", flat)
                self.assertRegex(numbers, r"Blank +5 +71\.4%")
                self.assertIn("a missing code (wgt 99): 1", numbers)
                self.assertIn("every column blank: 1", numbers)
                self.assertIn("wgt or divisor blank: 2", numbers)
                self.assertIn("a division by 0: 1", numbers)
                self.assertIn("adj blank, counted as 0: 1", numbers)
                self.assertIn("matching population ratios do not validate the adjustment", flat)
                checker = json.loads((root / "checker.json").read_text())
                rule = finding(checker["report"], "weight_rule")
                self.assertEqual("review", rule["status"])
                self.assertEqual("arithmetic", rule["metrics"]["operation"])


if __name__ == "__main__":
    unittest.main()
