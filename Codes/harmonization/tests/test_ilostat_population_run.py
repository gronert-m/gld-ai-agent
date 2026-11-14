"""The population from ILOSTAT in a harmonization run: the fetch line, the
fetch question, the plan page row and the weight card.

Added (2026-10-03, ilopop). Owner, 2026-10-03, on the offer "When the WDI
data service fails, as it did today, the run would take the population from
ILOSTAT instead": "Yes. take it from ILOSTAT".

Every survey, population and weight in here is invented. Every web answer
comes from the fake opener of test_benchmark_tools, and the module refuses a
network socket, so no test touches the network. No model call happens.
(C) marks a test that a check stops a fault, (W) a test that correct work
gets through.
"""
from __future__ import annotations

import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import code_built  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
from test_benchmark_tools import Lines, Opener, no_web, survey_folder  # noqa: E402
import test_weight_card as weight_tests  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a benchmark test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


ADULTS = benchmarks.POPULATION_15_SERIES[0]
CHILDREN = benchmarks.POPULATION_0_14_SERIES[0]
ILO = benchmarks.ILOSTAT_POPULATION
# The ILOSTAT rate series of the fetch answer; the WDI request fails.
RATES = {"UNE_DEAP_SEX_AGE_RT_A": [(2024, 8.0)]}
WDI_DOWN = {"SP.POP.TOTL": OSError("HTTP Error 502: Bad Gateway")}


def ilostat_block(total=None, adults=None, year=2024, failed=0) -> dict:
    """A saved benchmarks.json whose populations come from ILOSTAT."""
    return {"survey": "TST_2024_LFS", "country": "TST", "year": 2024,
            "sources": {"wdi": {"url": None, "values": {"SP.POP.TOTL": None}}},
            "failed_requests": failed,
            "population": {
                "total": {"source": ILO if total else None, "year": year,
                          "value": total},
                "aged_15_plus": {"source": ILO if adults else None, "year": year,
                                 "value": adults}}}


class TheFetchLineTests(unittest.TestCase):
    """The fetch line of the start names the fallback (brief item 4)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = survey_folder(self._tmp.name)
        self.cache = benchmarks.cache_path(self.survey)
        bt.clear()
        self.addCleanup(bt.clear)

    def after_yes(self, opener) -> list[str]:
        held = Lines("yes", "no")
        bt.start(self.survey, held.screen, opener=opener)
        answered = held.lines.index(bt.FETCH_PROMPT + "yes")
        return held.lines[answered + 1:]

    def test_wdi_fails_and_the_population_comes_from_ilostat(self):
        # (W) The case of 2026-10-03: WDI answers 502, ILOSTAT answers.
        lines = self.after_yes(Opener(wdi=WDI_DOWN, ilostat={
            **RATES, ADULTS: [(2024, 2500.0)], CHILDREN: [(2024, 1200.0)]}))
        # CHANGED (2026-10-04, code compare): the fetch also sends the 4
        # requests of the stored series, which answer, so the line counts 13
        # web requests. It said "1 of 9". Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): 14 web requests, with the
        # request of its own of the empstat series of ILOSTAT. It said "1 of
        # 13". Owner, 2026-10-08: "how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): 16 web requests, with the 2
        # more requests of the lstatus counts. It said "1 of 14". Owner,
        # 2026-10-25: "So can we pull the counts instead of the percent".
        # CHANGED (2026-11-14, industry counts): 17 web requests, with
        # the request of the industry series of ILOSTAT in code form. It said
        # "1 of 16".
        self.assertEqual(["flag  benchmark fetch: population of 2024, WDI 0 of 9, "
                          "ILOSTAT 3 of 11, 1 of 17 web requests failed",
                          "  WDI did not answer; the population comes from ILOSTAT "
                          "(UN estimates)."], lines)
        cache = benchmarks.read_cache(self.cache)
        self.assertEqual(3_700_000.0, benchmarks.population(cache))
        self.assertEqual(ILO, cache["population"]["total"]["source"])

    def test_an_ilostat_population_of_another_year_names_it(self):
        lines = self.after_yes(Opener(wdi={"SL.UEM.TOTL.ZS": [(2024, 9.0)]}, ilostat={
            **RATES, ADULTS: [(2022, 2500.0)], CHILDREN: [(2022, 1200.0)]}))
        self.assertEqual(["ok    benchmark fetch: population of 2022 (ILOSTAT 2022, 2 "
                          "years before the survey), WDI 1 of 9, ILOSTAT 3 of 11",
                          "  WDI has no population within 5 years of 2024; the "
                          "population comes from ILOSTAT (UN estimates)."], lines)

    def test_both_fail_give_one_line_and_no_population(self):
        # (C) WDI and the two ILOSTAT population requests fail: one line, no
        # population, as before the fallback.
        lines = self.after_yes(Opener(wdi=WDI_DOWN, ilostat={
            **RATES, ADULTS: OSError("off"), CHILDREN: OSError("off")}))
        # CHANGED (2026-10-04, code compare): 13 web requests, with the 4 of
        # the stored series. It said "3 of 9". Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): 14 web requests, with the
        # request of its own of the empstat series of ILOSTAT. It said "3 of
        # 13". Owner, 2026-10-08: "how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): 16 web requests, with the 2
        # more requests of the lstatus counts. It said "3 of 14". Owner,
        # 2026-10-25: "So can we pull the counts instead of the percent".
        # CHANGED (2026-11-14, industry counts): 17 web requests, with
        # the request of the industry series of ILOSTAT in code form. It said
        # "3 of 16".
        self.assertEqual(["flag  benchmark fetch: no WDI population within 5 years of "
                          "2024, WDI 0 of 9, ILOSTAT 3 of 11, 3 of 17 web requests "
                          "failed. The weight card shows no population."], lines)
        self.assertFalse(benchmarks.holds_population(benchmarks.read_cache(self.cache)))
        self.assertTrue(bt.needs_fetch(self.survey))

    def test_only_the_population_aged_15_plus_from_ilostat(self):
        # The children fail: no total population, and the line under it says
        # that the population aged 15+ comes from ILOSTAT.
        lines = self.after_yes(Opener(wdi=WDI_DOWN, ilostat={
            **RATES, ADULTS: [(2024, 2500.0)], CHILDREN: OSError("off")}))
        # CHANGED (2026-10-04, code compare): 13 web requests, with the 4 of
        # the stored series. It said "2 of 9". Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): 14 web requests, with the
        # request of its own of the empstat series of ILOSTAT. It said "2 of
        # 13". Owner, 2026-10-08: "how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): 16 web requests, with the 2
        # more requests of the lstatus counts. It said "2 of 14". Owner,
        # 2026-10-25: "So can we pull the counts instead of the percent".
        # CHANGED (2026-11-14, industry counts): 17 web requests, with
        # the request of the industry series of ILOSTAT in code form. It said
        # "2 of 16".
        self.assertEqual(["flag  benchmark fetch: no WDI population within 5 years of "
                          "2024, WDI 0 of 9, ILOSTAT 3 of 11, 2 of 17 web requests "
                          "failed. The weight card shows no population.",
                          "  WDI did not answer; the population aged 15+ comes from "
                          "ILOSTAT (UN estimates)."], lines)
        cache = benchmarks.read_cache(self.cache)
        self.assertEqual(2_500_000.0, benchmarks.population_15_plus(cache))


class TheQuestionAndThePlanRowTests(unittest.TestCase):
    """needs_fetch and the plan page row accept an ILOSTAT population (brief
    item 2)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = survey_folder(self._tmp.name)
        self.cache = benchmarks.cache_path(self.survey)
        self.cache.parent.mkdir(parents=True)

    def plant(self, body) -> None:
        # CHANGED (2026-10-04, code compare): each planted cache also holds
        # the block of the stored series, as a fetch since 2026-10-04 writes
        # it, because a cache with no block asks the fetch question again. So
        # each test still asks for its own reason (a failed request, no
        # population). The assertions do not change. Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        self.cache.write_text(json.dumps({**body, "shortlist": {"series": {}}}),
                              encoding="utf-8")

    def test_an_ilostat_population_is_a_population(self):
        # (W) No failed request: no fetch question, and the row is done.
        self.plant(ilostat_block(total=3_700_000.0))
        self.assertFalse(bt.needs_fetch(self.survey))
        self.assertTrue(plan_page.benchmarks_hold_values(self.survey))
        held = Lines("yes")
        bt.clear()
        self.addCleanup(bt.clear)
        bt.start(self.survey, held.screen, opener=no_web)
        self.assertEqual([], held.asked)

    def test_the_weight_rule_gets_the_ilostat_populations(self):
        # (W) The weight rule reads both populations from the block.
        self.plant(ilostat_block(total=3_700_000.0, adults=2_500_000.0))
        self.assertEqual({code_built.TOTAL_POPULATION: 3_700_000.0,
                          code_built.POPULATION_15_PLUS: 2_500_000.0},
                         code_built.weight_populations(self.survey))

    def test_a_failed_wdi_request_still_asks_again(self):
        # The rule of 2026-10-03 (compare) stays: a failed request asks the
        # fetch question again, because the WDI rates are missing. The row is
        # done, because the file holds a population.
        self.plant(ilostat_block(total=3_700_000.0, failed=1))
        self.assertTrue(bt.needs_fetch(self.survey))
        self.assertTrue(plan_page.benchmarks_hold_values(self.survey))

    def test_no_population_in_the_block_is_no_population(self):
        # (C) A block with no ILOSTAT value, or a WDI entry with no WDI value,
        # holds no population.
        for body in (ilostat_block(adults=2_500_000.0),
                     {"year": 2024, "sources": {}, "population": {"total": {
                         "source": "WDI", "year": 2024, "value": 3_700_000.0}}}):
            with self.subTest(body=body):
                self.plant(body)
                self.assertTrue(bt.needs_fetch(self.survey))
                self.assertFalse(plan_page.benchmarks_hold_values(self.survey))


class TheYearLineTests(unittest.TestCase):
    """The line under a population names the source when it is ILOSTAT
    (brief item 3)."""

    def test_the_ilostat_line(self):
        self.assertEqual("population of 2003, ILOSTAT (UN estimates)",
                         proposal_review.population_year_line("population", 2003, 2003,
                                                              ILO))
        self.assertEqual("population aged 15+ of 2001, ILOSTAT (UN estimates): "
                         "ILOSTAT 2001, 2 years before the survey",
                         proposal_review.population_year_line("population aged 15+",
                                                              2001, "2003", ILO))
        # (W) A WDI population keeps its line, and no line for the survey year.
        self.assertIsNone(proposal_review.population_year_line("population", 2003,
                                                               2003, "WDI"))
        self.assertEqual("population of 2001, the latest WDI year: WDI 2001, 2 years "
                         "before the survey",
                         proposal_review.population_year_line("population", 2001,
                                                              2003, "WDI"))


class TheWeightCardTests(weight_tests.WeightRunCase):
    """The weight card of a SUR run with the populations from ILOSTAT."""

    def plant(self, year):
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / "benchmarks.json").write_text(json.dumps(
            ilostat_block(total=2.75, adults=2.5, year=year)), encoding="utf-8")

    def test_the_card_names_the_source_and_the_year(self):
        self.plant(2024)
        card, _text = self.run_card()
        numbers = weight_tests.numbers_block(card)
        self.assertRegex(numbers, r"\n *total population 2024 +2\.75\n")
        self.assertRegex(numbers, r"\n *population aged 15\+ 2024 +2\.50\n")
        joined = " ".join(numbers.split())
        self.assertIn("total population 2024 2.75 population of 2024, ILOSTAT "
                      "(UN estimates)", joined)
        self.assertIn("population aged 15+ 2024 2.50 population aged 15+ of 2024, "
                      "ILOSTAT (UN estimates)", joined)
        self.assertNotIn("WDI", numbers)
        self.assertNotIn(proposal_review.POPULATION_MISSING, numbers)
        self.assertIn("ratio", numbers)

    def test_a_year_that_is_not_the_survey_year_keeps_the_flag(self):
        self.plant(2022)
        card, _text = self.run_card()
        joined = " ".join(weight_tests.numbers_block(card).split())
        self.assertIn("population of 2022, ILOSTAT (UN estimates): ILOSTAT 2022, 2 "
                      "years before the survey", joined)
        self.assertIn("population aged 15+ of 2022, ILOSTAT (UN estimates): ILOSTAT "
                      "2022, 2 years before the survey", joined)


if __name__ == "__main__":
    unittest.main()
