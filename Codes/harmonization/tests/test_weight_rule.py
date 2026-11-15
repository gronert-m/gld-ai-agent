"""The weight rule (build B4b, item 16).

Added (2026-10-01, B4b item 16). The owner approved the B4b spec on
2026-10-01: "yes approve". Owner, 2026-10-01 (BUILD-PLAN.md section 8 item 1
and section 7 question 5, "yes that makes sense"): "compare the sums with
the population of the weight's universe; within 10% is close; an annual
source weight gives weight = source and no weight_q; a period weight gives
weight_q = source and weight = source / k; any other result shows the
ratios, and the agent reasons. The benchmark step also fetches the
population aged 15 and over."

Every weight, period, population and value in here is invented. The run
tests use the invented survey of the whole run with an invented quarter
column (test_weight_card.WeightRunCase), whose assembled weight column holds
1.25, 1.50, 0.75 and 2.0, and an invented benchmarks.json. One scripted
runner answers every session, so no model call and no network call
happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import code_built  # noqa: E402
import constructions  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_weight_card as twc  # noqa: E402
from test_checker_layer import handler_result  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402

NAN = float("nan")
TOTAL = code_built.TOTAL_POPULATION
ADULTS = code_built.POPULATION_15_PLUS


def period_proposal(variable="weight", column="wgt", period="quarter"):
    """An invented weight proposal that divides a weight for each period by
    k, the number of periods of the period column in the file."""
    proposal = base(variable)
    proposal["sources"] = [source(column), source(period)]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "divide_by_periods",
        "source_id": column, "period_id": period, "evidence_refs": ["e1"],
        "explanation": "The invented weight expands each quarter.",
    }
    return proposal


def copy_proposal(variable="weight", column="wgt"):
    """An invented copy of a source weight column."""
    proposal = base(variable)
    proposal["sources"] = [source(column)]
    proposal["construction"]["source_id"] = column
    return proposal


def arithmetic_proposal(variable="weight", column="wgt"):
    """A documented scale conversion that keeps the source's time basis."""
    proposal = copy_proposal(variable, column)
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "arithmetic",
        "formula": {"multiply": [
            {"source_id": column, "unit": "thousands of people", "if_blank": "blank"},
            {"number": 1000}]},
        "evidence_refs": ["e1"],
        "explanation": "The invented documentation stores the weight in thousands.",
    }
    return proposal


def facts(verdict, *, source="wgt", population=TOTAL, period="quarter", periods=4):
    """Invented facts of the rule, as code_built.weight_facts gives them."""
    return {"source": source, "verdict": verdict, "population": population,
            "close": code_built.WEIGHT_CLOSE, "periods": periods, "period": period,
            "ratio_whole": {TOTAL: 1.0}, "ratio_periods": {}}


def finding(result, check):
    return next(item for item in result["findings"] if item["check"] == check)


class TheRuleTests(unittest.TestCase):
    """code_built.weight_rule, the verdict from the sums."""

    def test_an_annual_weight(self):
        # W = 1000 is within 10% of the total population 1050.
        rule = code_built.weight_rule([250.0, 250.0, 250.0, 250.0], None,
                                      {TOTAL: 1050.0, ADULTS: 700.0})
        self.assertEqual("annual", rule["verdict"])
        self.assertEqual(TOTAL, rule["population"])
        self.assertEqual(1, rule["periods"])
        self.assertIsNone(rule["period"])
        self.assertEqual({}, rule["ratio_periods"])
        self.assertAlmostEqual(1000 / 1050, rule["ratio_whole"][TOTAL], places=4)

    def test_a_weight_for_each_period(self):
        # Four quarters, each sum 100, within 10% of the population aged 15
        # and over (105); the whole-file sum 400 is close to no population.
        values = [50.0] * 8
        periods = [1, 1, 2, 2, 3, 3, 4, 4]
        rule = code_built.weight_rule(values, periods, {TOTAL: 150.0, ADULTS: 105.0},
                                      period_name="quarter")
        self.assertEqual("period", rule["verdict"])
        self.assertEqual(ADULTS, rule["population"])
        self.assertEqual(4, rule["periods"])
        self.assertEqual("quarter", rule["period"])
        self.assertEqual(4, len(rule["ratio_periods"][ADULTS]))

    def test_two_kinds_for_two_populations_is_other(self):
        # Annual holds for the total population (400) and period holds for
        # the population aged 15 and over (100): the agent reasons.
        rule = code_built.weight_rule([50.0] * 8, [1, 1, 2, 2, 3, 3, 4, 4],
                                      {TOTAL: 400.0, ADULTS: 100.0},
                                      period_name="quarter")
        self.assertEqual("other", rule["verdict"])
        self.assertIsNone(rule["population"])

    def test_nothing_close_is_other(self):
        rule = code_built.weight_rule([1.25, 1.5, 0.75, 2.0], [1, 2, 1, 2],
                                      {TOTAL: 2.75}, period_name="quarter")
        self.assertEqual("other", rule["verdict"])
        self.assertAlmostEqual(2.0, rule["ratio_whole"][TOTAL])
        self.assertEqual([0.7273, 1.2727], rule["ratio_periods"][TOTAL])

    def test_no_population(self):
        rule = code_built.weight_rule([1.0, 2.0], None, {TOTAL: None, ADULTS: None})
        self.assertEqual("no_population", rule["verdict"])
        self.assertEqual({}, rule["ratio_whole"])
        # A population of 0 or below is no population either.
        self.assertEqual("no_population", code_built.weight_rule(
            [1.0], None, {TOTAL: 0, ADULTS: -5.0})["verdict"])

    def test_one_period_with_a_close_sum_is_annual(self):
        rule = code_built.weight_rule([500.0, 500.0], [3, 3], {TOTAL: 1000.0},
                                      period_name="quarter")
        self.assertEqual("annual", rule["verdict"])
        self.assertEqual(1, rule["periods"])

    def test_the_ten_percent_edge(self):
        # CHECKER K4: the difference form. 1100 and 900 are close to 1000,
        # and 1100.1 and 899.9 are not.
        for total in (1100.0, 900.0):
            with self.subTest(total=total):
                self.assertEqual("annual", code_built.weight_rule(
                    [total], None, {TOTAL: 1000.0})["verdict"])
        for total in (1100.1, 899.9):
            with self.subTest(total=total):
                self.assertEqual("other", code_built.weight_rule(
                    [total], None, {TOTAL: 1000.0})["verdict"])

    def test_a_blank_period_and_a_period_of_spaces_are_not_periods(self):
        # CHECKER K3: a text of spaces is blank, as the checker reads it.
        rule = code_built.weight_rule([100.0, 100.0, 7.0, 9.0], ["Q1", "Q2", "", "  "],
                                      {ADULTS: 100.0}, period_name="quarter")
        self.assertEqual(2, rule["periods"])
        self.assertEqual("period", rule["verdict"])

    def test_the_facts_hold_no_row_value(self):
        rule = code_built.weight_rule([123.456, 654.321], [1, 2], {TOTAL: 777.0},
                                      period_name="quarter")
        text = json.dumps(rule)
        self.assertNotIn("123.456", text)
        self.assertNotIn("654.321", text)


class TheOperationTests(unittest.TestCase):
    """divide_by_periods in Python: constructions.divide_by_periods and the
    row function of the executor."""

    def test_k_counts_the_distinct_nonblank_periods(self):
        self.assertEqual(3, constructions.period_count(
            ["Q1", "Q2", "Q1", "", "Q3", "  ", None]))
        self.assertEqual(2, constructions.period_count([1, 2.0, 1.0, NAN, None]))
        self.assertEqual(0, constructions.period_count(["", "  ", None]))

    def test_one_row(self):
        self.assertEqual((2.5, False), constructions.divide_by_periods(10, 4))
        self.assertEqual((None, False), constructions.divide_by_periods(None, 4))
        self.assertEqual((None, False), constructions.divide_by_periods(NAN, 4))
        self.assertEqual((None, False), constructions.divide_by_periods(-99, 4, [-99]))
        # The other direction: a text value is counted.
        self.assertEqual((None, True), constructions.divide_by_periods("12", 4))

    def test_the_executor_divides_by_k(self):
        before = {"wgt": [9.0, 3.0, NAN, -99.0, 6.0],
                  "quarter": ["Q1", "Q2", "Q3", "  ", ""]}
        proposal = period_proposal()
        proposal["sources"][0]["missing_codes"] = [-99]
        execution = executor.execute_variable(
            proposal, before, column_types={"wgt": "numeric", "quarter": "string"})
        self.assertEqual([3.0, 1.0, None, None, 2.0], execution.result.after["weight"])
        self.assertEqual("divide_by_periods", execution.display["operation"])
        self.assertEqual(0, execution.display["unmapped_rows"])

    def test_a_text_source_and_a_period_with_no_value_stop(self):
        # CHANGED (2026-11-15, the column types): code gives the text weight
        # source the key conversion, so it divides the numbers. The test
        # asserted the stop "The weight source wgt is not numeric". Owner,
        # 2026-11-15: "lets make sure nothing will interrupt that or no
        # execution error would occur".
        before = {"wgt": ["9", "3"], "quarter": ["Q1", "Q2"]}
        run = executor.execute_variable(period_proposal(), before,
                                        column_types={"wgt": "string",
                                                      "quarter": "string"})
        self.assertEqual([4.5, 1.5], list(run.result.after["weight"]))
        before = {"wgt": [9.0, 3.0], "quarter": ["", "  "]}
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "The period column quarter has no value"):
            executor.execute_variable(period_proposal(), before,
                                      column_types={"wgt": "numeric",
                                                    "quarter": "string"})
        # The checker replay has no column types: a text value then decides.
        with self.assertRaisesRegex(constructions.OperationError, "not numeric"):
            constructions.row_function(period_proposal(),
                                       {"wgt": [1.0, "x"], "quarter": [1, 2]})


class TheSchemaTests(unittest.TestCase):

    def test_a_weight_proposal_validates(self):
        catalog.validate_proposal(period_proposal(),
                                  available_columns={"wgt", "quarter"})

    def test_weight_q_refuses_the_shape(self):
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(period_proposal("weight_q"),
                                      available_columns={"wgt", "quarter"})

    def test_an_unknown_period_column_is_a_repairable_refusal(self):
        proposal = period_proposal()
        proposal["construction"]["period_id"] = "NotThere"
        with self.assertRaisesRegex(catalog.ProposalReferenceError, "Unknown source"):
            catalog.validate_proposal(proposal, available_columns={"wgt", "quarter"})

    def test_the_registry_and_the_policy_hold_the_operation(self):
        operation = catalog.OPERATIONS["divide_by_periods"]
        self.assertEqual(("calculation_or_derivation", ("weight",), False),
                         (operation.strategy, operation.variables, operation.code_only))
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        self.assertEqual(["divide_by_periods", "arithmetic"], policies["weight"]["operations"])
        self.assertEqual(["arithmetic"], policies["weight_q"]["operations"])
        rule = next(item for item in policies["weight"]["requirements"]
                    if item["id"] == "time_basis")
        self.assertEqual("User decision", rule["source_heading"])
        self.assertIn("Within 10% is close.", rule["statement"])
        period = next(item for item in policies["weight_q"]["requirements"]
                      if item["id"] == "period_rule")
        self.assertEqual("User decision", period["source_heading"])


class TheCheckTests(unittest.TestCase):
    """The check weight_rule holds the proposal to the verdict."""

    def check(self, variable, proposal, rule):
        result = handler_result(variable, "weight", {variable: [1.0, 2.0]},
                                p=proposal, ctx=({"weight_rule": rule}
                                                 if rule is not None else None))
        return finding(result, "weight_rule")

    # CHANGED (2026-10-27, check audit): a construction that differs from the
    # verdict gave "fail". It gives review with the metric differs, and [a]
    # stays open (item CF-02, owner: "Override that! I'm already telling you
    # what to do."). The messages and the pass of the rule do not change.
    def test_annual(self):
        self.assertEqual("pass", self.check("weight", copy_proposal(),
                                            facts("annual"))["status"])
        retained = copy_proposal(column="weight")
        retained["construction"]["strategy"] = "verified_gld_variable_retained"
        retained["construction"].pop("conversion")
        self.assertEqual("pass", self.check("weight", retained,
                                            facts("annual", source="weight"))["status"])
        found = self.check("weight", period_proposal(), facts("annual"))
        self.assertEqual(("review", True), (found["status"], found["metrics"]["differs"]))
        self.assertEqual("wgt is an annual weight: weight is a copy of wgt.",
                         found["message"])
        found = self.check("weight_q", copy_proposal("weight_q"), facts("annual"))
        self.assertEqual(("review", "wgt is an annual weight, so weight_q stays missing."),
                         (found["status"], found["message"]))

    def test_period(self):
        self.assertEqual("pass", self.check("weight", period_proposal(),
                                            facts("period"))["status"])
        found = self.check("weight", copy_proposal(), facts("period"))
        self.assertEqual("review", found["status"])
        self.assertEqual("wgt is a weight for each quarter period: weight is wgt / 4 "
                         "(divide_by_periods).", found["message"])
        # The other period column gives the review too.
        self.assertEqual("review", self.check("weight", period_proposal(period="month"),
                                              facts("period"))["status"])
        self.assertEqual("pass", self.check("weight_q", copy_proposal("weight_q"),
                                            facts("period"))["status"])
        found = self.check("weight_q", copy_proposal("weight_q", column="other"),
                           facts("period"))
        self.assertEqual("review", found["status"])
        self.assertEqual("wgt is a weight for each quarter period: weight_q is a copy "
                         "of wgt.", found["message"])

    def test_other_and_no_context_are_review(self):
        found = self.check("weight", copy_proposal(), facts("other"))
        self.assertEqual(("review", "No sum is within 10% of a population. The agent "
                          "reasons; the card shows the ratios."),
                         (found["status"], found["message"]))
        for rule in (None, facts("no_population", population=None)):
            with self.subTest(rule=rule):
                found = self.check("weight", copy_proposal(), rule)
                self.assertEqual("review", found["status"])
                self.assertIn("the weight rule cannot run", found["message"])

    def test_the_metrics(self):
        found = self.check("weight", copy_proposal(), facts("annual"))
        self.assertEqual({"verdict", "source", "population", "periods", "period",
                          "close", "ratio_whole", "ratio_periods"},
                         set(found["metrics"]))

    def test_arithmetic_reviews_documented_scale_for_every_source_verdict(self):
        for variable in ("weight", "weight_q"):
            for verdict in ("annual", "period", "other", "no_population", None):
                with self.subTest(variable=variable, verdict=verdict):
                    rule = facts(verdict) if verdict is not None else None
                    snapshot = json.dumps(rule, sort_keys=True)
                    found = self.check(variable, arithmetic_proposal(variable), rule)
                    self.assertEqual("review", found["status"])
                    self.assertEqual("arithmetic", found["metrics"]["operation"])
                    self.assertEqual(verdict, found["metrics"]["verdict"])
                    self.assertIn("documented formula and scale factor", found["message"])
                    self.assertIn("output time basis", found["message"])
                    self.assertIn("Population ratios do not validate", found["message"])
                    self.assertEqual(snapshot, json.dumps(rule, sort_keys=True))
                    if rule is not None:
                        for key, value in rule.items():
                            self.assertEqual(value, found["metrics"][key])
                    if variable == "weight_q":
                        self.assertIn("do not turn it into an annual weight", found["message"])

    def test_arithmetic_keeps_monthly_output_totals_and_weight_checks(self):
        proposal = arithmetic_proposal("weight_q")
        result = handler_result(
            "weight_q", "weight",
            {"weight_q": [1000.0, 2000.0, None, 0.0, -10.0], "month": [1, 2, 2, 3, 3]},
            p=proposal, ctx={"period_keys": ["month"],
                             "weight_rule": facts("period", period="month", periods=3)})
        rule = finding(result, "weight_rule")
        self.assertEqual("review", rule["status"])
        self.assertEqual("month", rule["metrics"]["period"])
        summary = finding(result, "weight_summary")["metrics"]
        self.assertEqual(2990.0, summary["sum"])
        self.assertEqual(4, summary["nonmissing"])
        self.assertEqual({"period": "month", "period_count": 3,
                          "sums": [{"code": 1, "sum": 1000.0},
                                   {"code": 2, "sum": 2000.0},
                                   {"code": 3, "sum": -10.0}]}, summary["periods"])
        self.assertEqual("review", finding(result, "weight_positive")["status"])
        self.assertEqual("review", finding(result, "weight_zero")["status"])

    def test_arithmetic_with_multiple_sources_needs_review_without_a_source_verdict(self):
        proposal = arithmetic_proposal("weight_q")
        proposal["sources"].append(source("adjustment"))
        proposal["construction"]["formula"]["multiply"].append({
            "source_id": "adjustment", "unit": "factor", "if_blank": "blank"})
        found = self.check("weight_q", proposal, None)
        self.assertEqual("review", found["status"])
        self.assertIsNone(found["metrics"]["source"])
        self.assertIsNone(found["metrics"]["verdict"])


def write_benchmarks(work: Path, values: dict) -> None:
    """An invented benchmarks.json with the given WDI values."""
    work.mkdir(parents=True, exist_ok=True)
    (work / "benchmarks.json").write_text(json.dumps({
        "survey": "TST_2024_LFS", "country": "TST", "year": 2024,
        "sources": {"wdi": {"url": "fixture", "values": values}}}),
        encoding="utf-8")


def divided(opening):
    """The model's proposal of weight: the assembled weight divided by the
    periods of quarter. The assembled weight stays as weight_src."""
    proposal = twc.weight_retained()
    proposal["sources"] = [{"id": "weight", "kind": "raw_answer", "missing_codes": []},
                           {"id": "quarter", "kind": "raw_answer", "missing_codes": []}]
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "divide_by_periods",
        "source_id": "weight", "period_id": "quarter", "evidence_refs": ["e1"],
        "explanation": "The invented weight expands each quarter."}
    return code_built.keep_assembled(proposal, {"weight"})


class TheCardTests(twc.WeightRunCase):
    """The weight card in a SUR run of the invented survey."""

    def run_sur(self, proposal, *answers):
        script = rf.RunScript()
        script.find_columns["weight"] = ["weight"]
        script.proposals["weight"] = proposal
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held, text)
        start = next(index for index, line in enumerate(lines)
                     if line.endswith(" - weight"))
        end = next(index for index, line in enumerate(lines)
                   if line.startswith("weight >"))
        return "\n".join(lines[start:end]), text, script

    def test_an_annual_weight_gives_its_rule_line(self):
        # The whole-file sum 5.50 is within 10% of the total population 5.25.
        write_benchmarks(self.work, {"SP.POP.TOTL": 5.25})
        card, text, script = self.run_sur(lambda opening: twc.weight_retained(),
                                          "k", "k", "k", "k", "k", "k", "a", "k", "k")
        flat = " ".join(card.split())
        self.assertIn("rule: an annual weight. The whole-file sum is within 10% of the "
                      "total population, so weight = weight and weight_q stays "
                      "missing.", flat)
        self.assertNotIn("WDI population aged 15+", card)
        self.assertIn("weight approved", text)
        # The fill evidence of the SUR batch holds the facts of the
        # shortlisted weight column.
        fills = [item for item in script.sessions if item.get("kind") == "section_fill_task"]
        evidence = fills[0]["opening"]["evidence"]
        self.assertEqual(["weight"], list(evidence["weight_rule"]))
        self.assertEqual("annual", evidence["weight_rule"]["weight"]["verdict"])
        self.assertEqual("quarter", evidence["weight_rule"]["weight"]["period"])

    def test_the_population_aged_15_and_over_line(self):
        write_benchmarks(self.work, {"SP.POP.TOTL": 2.75, "SP.POP.1564.TO": 2.0,
                                     "SP.POP.65UP.TO": 0.75})
        card, _text, _script = self.run_sur(lambda opening: twc.weight_retained(),
                                            "k", "k", "k", "k", "k", "k", "a", "k", "k")
        self.assertRegex(card, r"WDI total population 2024 +2\.75\n")
        self.assertRegex(card, r"WDI population aged 15\+ 2024 +2\.75\n")
        self.assertIn("rule: no sum is within 10% of a population. The agent reasons; "
                      "see the ratios.", " ".join(card.split()))


class ThePeriodCardTests(twc.WeightRunCase):
    """An invented weight for each quarter: each quarter sum is 3.0."""

    extra = {"weight": [1.5, 1.5, 1.5, 1.5]}
    run_sur = TheCardTests.run_sur

    def setUp(self):
        super().setUp()
        # The total population is close to no sum; the population aged 15
        # and over (2.0 + 1.0) is close to each quarter sum.
        write_benchmarks(self.work, {"SP.POP.TOTL": 10.0, "SP.POP.1564.TO": 2.0,
                                     "SP.POP.65UP.TO": 1.0})

    # CHANGED (2026-10-27, check audit): the test asserted the fail line
    # "FAIL weight rule: ..." under the verdict and "A fail result cannot be
    # approved." after [a]. The check gives review now (item CF-02, owner:
    # "checks flag, never block"), so the card shows one flag line with the
    # construction of the rule, and [a] approves the copy that the agent
    # wrote. The message, the rule line and the ratios do not change.
    def test_a_copy_of_a_period_weight_gets_a_flag_under_the_verdict(self):
        # [a] approves the card at once, so the run takes one answer fewer
        # than the refused [a] and its "k" took.
        card, text, _script = self.run_sur(lambda opening: twc.weight_retained(),
                                           "k", "k", "k", "k", "k", "k", "a", "k",
                                           "k")
        # CHANGED (2026-10-09, the lstatus group): the check line wraps at
        # words under its text, in place of one line cut with "..." at the
        # card width (item 15). Owner rule since 2026-10-08: "we don't like
        # trunctation.... dont put ...". The assertion was the cut line
        # "... weight is weight / 2 (divide_by_per...". checker.json holds
        # the whole message, and the card now shows it whole too.
        self.assertIn("the construction differs from the weight rule: weight is a "
                      "weight for each quarter period: weight is weight / 2 "
                      "(divide_by_periods)", " ".join(card.split()))
        self.assertNotIn("FAIL weight rule", text)
        self.assertNotIn("(divide_by_per...", text)
        checker = json.loads(next(
            (self.work / "variables" / "weight" / "attempts").glob("*/checker.json")
        ).read_text())
        message = next(item["message"] for item in checker["report"]["findings"]
                       if item["check"] == "weight_rule")
        self.assertEqual("weight is a weight for each quarter period: weight is "
                         "weight / 2 (divide_by_periods).", message)
        self.assertNotIn("A fail result cannot be approved.", text)
        self.assertIn("Ready for your decision", card)
        self.assertIn("weight approved", text)
        flat = " ".join(card.split())
        self.assertIn("rule: a weight for each quarter period (k = 2). Each period sum "
                      "is within 10% of the population aged 15 and over, so weight_q = "
                      "weight and weight = weight / 2.", flat)
        # Each ratio uses the population of the rule (3.0).
        self.assertRegex(card, r"quarter 1 +3\.00   ratio 1\.00")

    def test_the_division_passes_and_shows_its_logic_line(self):
        card, text, _script = self.run_sur(divided, "k", "k", "k", "k", "k", "k", "a",
                                           "k", "k")
        self.assertIn("divide_by_periods: weight = weight / k, k = the periods of "
                      "quarter in the file", " ".join(card.split()))
        self.assertNotIn("FAIL weight rule", text)
        self.assertIn("weight approved", text)
        # The weights of the division: 1.5 / 2 on each row, so the sum is 3.
        self.assertRegex(card, r"sum of weights \(whole file\) +3\.00")


class TheFillEvidenceTests(unittest.TestCase):
    """The other direction: a batch with no weight variable gets no
    weight_rule key."""

    def test_a_batch_without_weight_has_no_facts(self):
        self.assertIsNone(section_session.weight_rule_facts(
            Path("."), {}, {"shortlist": {}}, ["subnatid1", "urban"], lambda: {}))
        # A weight batch with no column loader has no facts either.
        self.assertIsNone(section_session.weight_rule_facts(
            Path("."), {}, {"shortlist": {"weight": {"columns": ["w"]}}},
            ["weight"], None))

    def test_the_geo_fill_evidence_has_no_weight_rule_key(self):
        import test_section_fill as fill_tests  # noqa: PLC0415
        case = fill_tests.SectionFillCase(methodName="setUp")
        case.setUp()
        self.addCleanup(case.doCleanups)
        _result, runners = case.fill([case.three_good()])
        opening = json.loads(runners[0].texts[0])
        self.assertNotIn("weight_rule", opening["evidence"])

    def test_the_prompt_states_the_rule(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(encoding="utf-8").split())
        self.assertIn("weight and weight_q: the evidence holds `weight_rule` for each "
                      "candidate weight column.", text)
        self.assertIn("weight uses the operation `divide_by_periods` with the period "
                      "column of the verdict.", text)


# The texts of the 0.2 weight page that say the opposite of the weight rule
# (verifier of B4b, round 1). No section of the page may hold them.
OLD_PAGE_TEXTS = (
    "It is diagnostic evidence, not a universal instruction to divide every "
    "period weight.",
    "Use divisor tests only as validation evidence for a documented adjustment.",
    "Period stacking is indicated but no source evidence supports an annual "
    "adjustment.",
    "Dividing by the number of periods only because a benchmark ratio is close "
    "to that number.",
)
# The weight caution of schema-policies.json (verifier of B4b, round 1).
CAUTION = ("The table contains imputation and fixed-value examples; current "
           "guidance does not authorize manufacturing weights or fitting them to a "
           "benchmark. The weight rule compares the sums with the population only to "
           "decide between an annual weight and a weight for each period. The "
           "operation divide_by_periods divides by k, the number of periods in the "
           "file, and not by a ratio to the population.")
PAGE = catalog.ROOT / "SUR" / "VAR-weight.md"


def _flat(text):
    return " ".join(text.split())


def weight_policy():
    return json.loads((catalog.ROOT / "schema-policies.json").read_text())["weight"]


def rule_statement():
    return next(item["statement"] for item in weight_policy()["requirements"]
                if item["id"] == "time_basis")


def guidance_of(page_bytes):
    """The guidance sections that the weight contract gets from this page.

    Landing step L2 pins the weight page to the landing commit, and
    load_guidance then reads the page with git show. Here git show gives
    page_bytes, so the sections are the ones that the pin gives."""
    sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
    with mock.patch.object(catalog.subprocess, "check_output",
                           return_value=page_bytes):
        _metadata, sections, _provenance = catalog.load_guidance("weight", sources)
    return sections


def page_faults(sections):
    """The faults of weight guidance against the weight rule: "no rule" when
    the construction notes do not hold the time_basis statement, and each
    old text that a section holds. An empty list is no fault."""
    faults = []
    if _flat(rule_statement()) not in _flat(sections.get("Construction notes", "")):
        faults.append("no rule")
    text = _flat(" ".join(sections.values()))
    faults += [old for old in OLD_PAGE_TEXTS if _flat(old) in text]
    return faults


class ThePageTests(unittest.TestCase):
    """The weight page and its contract say the same as the weight rule.

    Added (2026-10-01, B4b item 16, verifier round 1). The build brief
    says: "A change to a policy statement changes the VAR page text in the
    same build, so that each page and its contract stay the same (the
    owner's VAR audit rule)". The owner approved the weight rule: "compare
    the sums with the population of the weight's universe; within 10% is
    close"."""

    def test_the_page_holds_the_rule(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertEqual([], page_faults(guidance_of(page.encode("utf-8"))))
        self.assertIn("| 2026-10-01 | 0.3 | The weight rule:", page)
        # The rest of the page stays.
        for kept in ("Prefer a person weight for an individual-level GLD file.",
                     "Benchmark totals must use a population with the same universe "
                     "and reference year as the weight.",
                     "Summing a period weight across stacked periods as if it were "
                     "an annual weight.",
                     "gen weight = ."):
            with self.subTest(kept=kept):
                self.assertIn(kept, page)

    def test_the_old_page_breaks_the_rule(self):
        # The other direction: the 0.2 page of the source commit (the page
        # that the contract reads until landing step L2) fails the check.
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        old = subprocess.check_output(
            ["git", "show", sources["source_commit"] + ":" + sources["files"]["weight"]],
            cwd=catalog.REPO)
        self.assertEqual(["no rule", *OLD_PAGE_TEXTS], page_faults(guidance_of(old)))

    def test_the_contract_after_the_pin_says_the_same(self):
        # The contract that the build gives when L2 pins the page.
        import csv  # noqa: PLC0415
        with (catalog.ROOT / "construction-strategies.csv").open() as stream:
            row = next(item for item in csv.DictReader(stream)
                       if item["gld_variable"] == "weight")
        page = PAGE.read_bytes()
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        with mock.patch.object(catalog.subprocess, "check_output", return_value=page):
            metadata, sections, provenance = catalog.load_guidance("weight", sources)
        contract, _output = catalog.build_pair("weight", weight_policy(), metadata,
                                               sections, provenance, row)
        knowledge = contract["x-gld"]
        self.assertEqual([], page_faults(knowledge["guidance"]))
        requirement = next(item for item in knowledge["semantic_requirements"]
                           if item["id"] == "time_basis")
        self.assertIn(_flat(requirement["statement"]),
                      _flat(knowledge["guidance"]["Construction notes"]))
        self.assertEqual([CAUTION], knowledge["cautions"])

    def test_the_caution_names_the_rule(self):
        self.assertEqual([CAUTION], weight_policy()["cautions"])
        contract = json.loads((catalog.ROOT / "contract schema"
                               / "contract_weight.json").read_text())
        self.assertEqual([CAUTION], contract["x-gld"]["cautions"])
        # The other direction: the weight_q caution does not change.
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        self.assertEqual(["Observed arithmetic constructions in the table are not "
                          "permission to annualize weight_q."],
                         policies["weight_q"]["cautions"])


# The texts of the 0.2 weight_q page that say the opposite of the weight
# rule (verifier of B4b, round 2): a monthly weight is a mistake there, and an
# annual weight is allowed when the documentation says so.
OLD_WEIGHT_Q_TEXTS = (
    "`weight_q` is the sampling weight used to produce estimates for each survey "
    "quarter.",
    "It does not represent an annual weight unless the source documentation says so.",
    "Populate `weight_q` only when the source documentation or weight behavior "
    "establishes that the weight expands one survey quarter.",
    "The source weight cannot be distinguished from an annual or monthly weight.",
    "Copying an annual or monthly weight into `weight_q` because quarterly records "
    "are present.",
)
# The weight_q policy texts of 8d8bdc8 that ask for one survey quarter.
OLD_WEIGHT_Q_POLICY = (
    "Establish quarterly expansion, person/household unit and population universe "
    "from source documentation or weight behavior.",
    "Copy a weight established to expand one survey quarter.",
)
MONTH = "A weight for each month also goes into `weight_q`"
WEIGHT_Q_PAGE = catalog.ROOT / "SUR" / "VAR-weight_q.md"


def weight_q_policy():
    return json.loads((catalog.ROOT / "schema-policies.json").read_text())["weight_q"]


def period_rule_statement():
    return next(item["statement"] for item in weight_q_policy()["requirements"]
                if item["id"] == "period_rule")


def weight_q_sections(page_bytes):
    """The guidance sections that the weight_q contract gets from this page,
    as guidance_of gives them for the weight page."""
    sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
    with mock.patch.object(catalog.subprocess, "check_output",
                           return_value=page_bytes):
        _metadata, sections, _provenance = catalog.load_guidance("weight_q", sources)
    return sections


def weight_q_faults(sections, text):
    """The faults of weight_q guidance against the weight rule: "no rule"
    when the construction notes do not hold the period_rule statement, "no
    month" when they do not say that a weight for each month goes into
    weight_q, and each old text that ``text`` holds. An empty list is no
    fault."""
    notes = _flat(sections.get("Construction notes", ""))
    faults = []
    if _flat(period_rule_statement()) not in notes:
        faults.append("no rule")
    if MONTH not in notes:
        faults.append("no month")
    faults += [old for old in OLD_WEIGHT_Q_TEXTS if _flat(old) in _flat(text)]
    return faults


def policy_texts(knowledge):
    """The requirement statements and the strategy notes of a policy or of
    the x-gld block of a contract, as one flat text. A policy holds the
    notes in strategy_notes; a contract holds them in allowed_strategies."""
    if "semantic_requirements" in knowledge:
        requirements, notes = (knowledge["semantic_requirements"],
                               knowledge["allowed_strategies"])
    else:
        requirements, notes = knowledge["requirements"], knowledge["strategy_notes"]
    return _flat(" ".join([item["statement"] for item in requirements]
                          + list(notes.values())))


class TheWeightQPageTests(unittest.TestCase):
    """The weight_q page and its contract say the same as the weight rule.

    Added (2026-10-01, B4b item 16, verifier round 2). The build brief says:
    "A change to a policy statement changes the VAR page text in the same
    build, so that each page and its contract stay the same (the owner's VAR
    audit rule)". The owner approved the weight rule: "a period weight gives
    weight_q = source and weight = source / k". code_built.weight_rule gives
    "period" for a weight for each month too, so the page may not call a
    monthly weight in weight_q a mistake."""

    check = TheCheckTests.check

    def test_the_page_holds_the_rule(self):
        page = WEIGHT_Q_PAGE.read_text(encoding="utf-8")
        self.assertEqual([], weight_q_faults(weight_q_sections(page.encode("utf-8")),
                                             page))
        self.assertIn("| 2026-10-01 | 0.3 | The weight rule:", page)
        # The rest of the page stays.
        for kept in ("Record whether it is a person or household weight and which "
                     "population universe it covers.",
                     "Do not divide or multiply `weight_q` to make an annual total.",
                     "Changing a period weight into an annual weight inside `weight_q`, "
                     "or applying an undocumented scale factor.",
                     "gen weight_q = ."):
            with self.subTest(kept=kept):
                self.assertIn(kept, page)

    def test_the_old_page_breaks_the_rule(self):
        # The other direction: the 0.2 page of the source commit (the page
        # that the contract reads until landing step L2) fails the check.
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        old = subprocess.check_output(
            ["git", "show", sources["source_commit"] + ":" + sources["files"]["weight_q"]],
            cwd=catalog.REPO)
        self.assertEqual(["no rule", "no month", *OLD_WEIGHT_Q_TEXTS],
                         weight_q_faults(weight_q_sections(old), old.decode("utf-8")))

    def test_the_contract_after_the_pin_says_the_same(self):
        # The contract that the build gives when L2 pins the page.
        import csv  # noqa: PLC0415
        with (catalog.ROOT / "construction-strategies.csv").open() as stream:
            row = next(item for item in csv.DictReader(stream)
                       if item["gld_variable"] == "weight_q")
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        with mock.patch.object(catalog.subprocess, "check_output",
                               return_value=WEIGHT_Q_PAGE.read_bytes()):
            metadata, sections, provenance = catalog.load_guidance("weight_q", sources)
        contract, _output = catalog.build_pair("weight_q", weight_q_policy(), metadata,
                                               sections, provenance, row)
        knowledge = contract["x-gld"]
        self.assertEqual([], weight_q_faults(knowledge["guidance"], " ".join(
            knowledge["guidance"].values())))
        texts = policy_texts(knowledge)
        self.assertIn(_flat(period_rule_statement()), texts)
        for old in OLD_WEIGHT_Q_POLICY:
            with self.subTest(old=old):
                self.assertNotIn(_flat(old), texts)

    def test_the_policy_and_the_contract_ask_for_no_one_quarter(self):
        contract = json.loads((catalog.ROOT / "contract schema"
                               / "contract_weight_q.json").read_text())
        for knowledge in (weight_q_policy(), contract["x-gld"]):
            texts = policy_texts(knowledge)
            self.assertIn(_flat(period_rule_statement()), texts)
            for old in OLD_WEIGHT_Q_POLICY:
                with self.subTest(old=old):
                    self.assertNotIn(_flat(old), texts)
        # The other direction: the contract of 8d8bdc8 holds both old texts.
        old = json.loads(subprocess.check_output(
            ["git", "show", "8d8bdc8:Environment Prepping/GLD Schema/contract schema/"
             "contract_weight_q.json"], cwd=catalog.REPO))
        texts = policy_texts(old["x-gld"])
        for text in OLD_WEIGHT_Q_POLICY:
            with self.subTest(text=text):
                self.assertIn(_flat(text), texts)

    def test_a_monthly_weight_goes_into_weight_q(self):
        # The verifier's case: twelve invented months, each sum 1000, with an
        # invented total population of 1000.
        rule = code_built.weight_rule([1000.0] * 12, list(range(1, 13)),
                                      {TOTAL: 1000.0}, period_name="month")
        self.assertEqual(("period", "month", 12),
                         (rule["verdict"], rule["period"], rule["periods"]))
        found = self.check("weight_q", copy_proposal("weight_q"),
                           facts("period", period="month", periods=12))
        self.assertEqual("pass", found["status"])
        # The page says the same.
        notes = weight_q_sections(WEIGHT_Q_PAGE.read_bytes())["Construction notes"]
        self.assertIn(MONTH, _flat(notes))
        # The other direction: an annual weight still gets the review in
        # weight_q. CHANGED (2026-10-27, check audit): it was "fail" (item
        # CF-02, owner: "checks flag, never block").
        found = self.check("weight_q", copy_proposal("weight_q"), facts("annual"))
        self.assertEqual(("review", True), (found["status"], found["metrics"]["differs"]))


class TheCardTextTests(unittest.TestCase):
    """weight_rule_line, the rule line of each verdict."""

    def test_each_verdict(self):
        self.assertIsNone(review.weight_rule_line(None))
        self.assertIsNone(review.weight_rule_line(facts("no_population")))
        self.assertIn("rule: an annual weight.", review.weight_rule_line(
            facts("annual")))
        self.assertEqual(
            "rule: a weight for each quarter period (k = 4). Each period sum is within "
            "10% of the population aged 15 and over, so weight_q = wgt and weight = "
            "wgt / 4.", review.weight_rule_line(facts("period", population=ADULTS)))
        self.assertEqual("rule: no sum is within 10% of a population. The agent "
                         "reasons; see the ratios.",
                         review.weight_rule_line(facts("other", population=None)))


if __name__ == "__main__":
    unittest.main()
