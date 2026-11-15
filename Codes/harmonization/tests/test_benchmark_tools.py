"""Tests of the benchmarks of a harmonization run (benchmark_tools.py).

Added (2026-10-02, benchmarks). Owner, 2026-10-02: "we need to give the agent
a WDI agent tool, like it can use the ILOStat and WDI to look up values for
population, etc...unemployment rates for a given year, etc.." and "ok do it".
His additions: "can it reason using information from WDI", "or maybe can it
look at the official report to see how they report education rates?", "if it
cannot find the report, then it should not keep looking for it... and stop
okay?" and "same thing for WDI if its not there, then lets say the exact year
is not there, then we can benchmark with other available information".

Every survey, population, rate, share, weight, page and table in here is
invented. Every web answer comes from a fake opener with the real response
shape (measured on 2026-10-02), and the module refuses a network socket, so
no test touches the network. No model call happens: the runners are
scripted. (C) marks a test that a check stops a fault, (W) a test that
correct work gets through.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import harmonize  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import run_fixtures as run_fx  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_document_access as docs  # noqa: E402
import test_section_run as run_tests  # noqa: E402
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


# ---------------------------------------------------------------------------
# the fakes
# ---------------------------------------------------------------------------


def wdi_body(rows) -> str:
    """A WDI answer: [meta, rows]. Each row is (id, year, value)."""
    return json.dumps([
        {"page": 1, "pages": 1, "per_page": 1000, "total": len(rows)},
        [{"indicator": {"id": ind}, "date": str(year), "value": value}
         for ind, year, value in rows]])


HEADER = ('"ref_area.label","source.label","indicator.label","sex.label",'
          '"classif1.label","time","obs_value","obs_status.label",'
          '"note_classif.label","note_indicator.label","note_source.label"')


def ilostat_body(rows) -> str:
    lines = [f'"Invented","LFS","Rate","Total","Age: 15+","{year}",{value},,,,""'
             for year, value in rows]
    return "﻿" + HEADER + "\n" + "\n".join(lines) + "\n"


class Opener:
    """Answers each URL by the first id that it names, and records it.

    ``wdi`` maps a WDI id to its (year, value) rows; ``ilostat`` maps an
    ILOSTAT indicator id to its rows. An id with an Exception raises it."""

    def __init__(self, wdi=None, ilostat=None):
        self.wdi = dict(wdi or {})
        self.ilostat = dict(ilostat or {})
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        if "api.worldbank.org" in url:
            asked = url.split("/indicator/", 1)[1].split("?", 1)[0].split(";")
            rows = []
            for ind in asked:
                found = self.wdi.get(ind, [])
                if isinstance(found, Exception):
                    raise found
                rows += [(ind, year, value) for year, value in found]
            return wdi_body(rows)
        if "rplumber.ilo.org" in url:
            asked = url.split("id=", 1)[1].split("&", 1)[0]
            found = self.ilostat.get(asked, [])
            if isinstance(found, Exception):
                raise found
            return ilostat_body(found)
        raise AssertionError(f"unexpected URL: {url}")


def no_web(url):
    raise AssertionError(f"a web call was made: {url}")


# An answer that is not the data, for example the page of a captive portal
# (Added 2026-10-03, benchmarks finish). The page is invented.
HTML_PAGE = ("<!DOCTYPE html>\n<html><head><title>Sign in to the network</title>"
             "</head>\n<body><p>Sign in to use this network.</p></body></html>\n")


class Lines:
    """A plan_page.Screen that keeps its lines and answers from a list."""

    def __init__(self, *answers):
        self.lines: list[str] = []
        self.asked: list[str] = []
        self.answers = list(answers)
        self.screen = plan_page.Screen(say=self.lines.append, ask=self.ask)

    def ask(self, prompt):
        self.asked.append(prompt)
        answer = self.answers.pop(0) if self.answers else None
        self.lines.append(prompt + ("" if answer is None else answer))
        return answer


class Store:
    """The approved columns of a run: weight and age."""

    def __init__(self, **columns):
        self.columns = columns

    def __contains__(self, name):
        return name in self.columns

    def column(self, name):
        return self.columns.get(name)


def survey_folder(tmp: str, name: str = "TST_2024_LFS") -> Path:
    """An invented survey folder in the GLD layout."""
    survey = Path(tmp) / name
    (survey / f"{name}_V01_M" / "Data").mkdir(parents=True)
    (survey / f"{name}_V01_M_V01_A_GLD" / "Work").mkdir(parents=True)
    return survey


FULL_FETCH = Opener(wdi={
    "SP.POP.TOTL": [(2024, 3_000_000.0)],
    "SP.POP.1564.TO": [(2024, 2_000_000.0)],
    "SP.POP.65UP.TO": [(2024, 300_000.0)],
    "SL.UEM.TOTL.ZS": [(2024, 9.5)]},
    ilostat={"UNE_DEAP_SEX_AGE_RT_A": [(2024, 8.0)]})


# ---------------------------------------------------------------------------
# the start: the fetch question and the look-up question
# ---------------------------------------------------------------------------


class TheStartTests(unittest.TestCase):
    """Brief item 1 and the consent of item 3."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = survey_folder(self._tmp.name)
        self.cache = benchmarks.cache_path(self.survey)
        bt.clear()
        self.addCleanup(bt.clear)

    def start(self, *answers, opener=None):
        held = Lines(*answers)
        found = bt.start(self.survey, held.screen, opener=opener)
        return found, held

    def test_yes_fetches_and_prints_one_line(self):
        opener = Opener(wdi=FULL_FETCH.wdi, ilostat=FULL_FETCH.ilostat)
        # CHANGED (2026-10-03, compare): the lookup question is gone, so the
        # answer is "yes" only, the fetch line is the last line, and the run
        # context allows the lookups. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        # The test asserted a blank line and the lookup question after the
        # fetch line, and lookups False after its "no".
        found, held = self.start("yes", opener=opener)
        self.assertTrue(self.cache.is_file())
        self.assertTrue(benchmarks.holds_population(benchmarks.read_cache(self.cache)))
        self.assertEqual(
            "Fetch the benchmark rates and the population for TST 2024?",
            held.lines[1])
        answered = held.lines.index(bt.FETCH_PROMPT + "yes")
        # One line after the answer, and nothing after it.
        # The fake answers the one ILOSTAT rate series for the 3 rows of the
        # unemployment rate (total, male, female).
        self.assertEqual(["ok    benchmark fetch: population of 2024, WDI 1 of 9, "
                          "ILOSTAT 3 of 11"], held.lines[answered + 1:])
        self.assertEqual([bt.FETCH_PROMPT], held.asked)
        self.assertTrue(found.lookups)
        self.assertIs(found, bt.context(benchmarks.cache_path(self.survey).parent))

    def test_the_consent_says_what_leaves_the_machine(self):
        _found, held = self.start("no", opener=no_web)
        text = "\n".join(held.lines)
        self.assertIn("It is free. It sends the country code TST and the year 2024 "
                      "to api.worldbank.org", text)
        self.assertIn("No survey data leaves this machine.", text)
        # CHANGED (2026-10-03, compare): the lookup question is gone. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        # The assertion was the text "The agents may look up WDI and ILOSTAT
        # values for TST. Each lookup sends the country code, the year and the
        # indicator id to api.worldbank.org or rplumber.ilo.org, and no survey
        # data. Allow? (y/n)". The test now asserts that no such question
        # comes; the fetch question above keeps its words. SECURITY.md says
        # what a lookup sends.
        self.assertNotIn("may look up", text)
        self.assertNotIn("Allow? (y/n)", text)
        self.assertEqual([bt.FETCH_PROMPT], held.asked)

    def test_no_and_the_end_of_input_print_one_line_and_go_on(self):
        # CHANGED (2026-10-03, compare): the lookup question is gone, so the
        # first answers are ("no",) and not ("no", "no"), the one line is the
        # last line, and the run context allows the lookups. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        # The test asserted a blank line after the one line and lookups False.
        for answers, line in ((("no",), bt.FETCH_NO), (("",), bt.FETCH_NO),
                              ((), bt.FETCH_NO_ANSWER)):
            with self.subTest(answers=answers):
                bt.clear()
                found, held = self.start(*answers, opener=no_web)
                self.assertIsNotNone(found, "the run goes on")
                self.assertTrue(found.lookups)
                self.assertFalse(self.cache.exists())
                prompt = next(index for index, text in enumerate(held.lines)
                              if text.startswith(bt.FETCH_PROMPT))
                self.assertEqual(line, held.lines[prompt + 1])
                self.assertEqual(prompt + 2, len(held.lines))

    def test_a_failed_fetch_prints_one_line_and_goes_on(self):
        # CHANGED (2026-10-03, ilopop): the network is off for the two ILOSTAT
        # population requests too. They are new: a fetch with no WDI
        # population asks ILOSTAT for it. Without this input they answered
        # with no row. The assertions do not change. Owner, 2026-10-03: "Yes.
        # take it from ILOSTAT".
        opener = Opener(wdi={"SP.POP.TOTL": OSError("the network is off")},
                        ilostat={"UNE_DEAP_SEX_AGE_RT_A": OSError("off"),
                                 "EMP_TEMP_SEX_ECO_NB_A": OSError("off"),
                                 "EMP_TEMP_SEX_STE_NB_A": OSError("off"),
                                 "EMP_TEMP_SEX_INS_NB_A": OSError("off"),
                                 "POP_2WAP_SEX_AGE_NB_A": OSError("off"),
                                 "CLD_2POP_SEX_AGE_NB_A": OSError("off"),
                                 # CHANGED (2026-10-04, code compare): the network
                                 # is off for the 4 requests of the stored series
                                 # too. They are new: the full fetch sends them
                                 # (shortlist.own_requests). Without this input they
                                 # answered with no row. The assertions do not
                                 # change. Owner, 2026-10-04: "yes, do that
                                 # shortlist, include occupation".
                                 "EMP_DWAP_SEX_AGE_RT_A": OSError("off"),
                                 "EAP_DWAP_SEX_AGE_RT_A": OSError("off"),
                                 "POP_XWAP_SEX_AGE_EDU_NB_A": OSError("off"),
                                 "EMP_TEMP_SEX_OCU_NB_A": OSError("off"),
                                 # CHANGED (2026-10-25, benchmark counts): the
                                 # network is off for the 4 count series of
                                 # lstatus too. They are new requests of the
                                 # stored series. The assertions do not change.
                                 "EMP_TEMP_SEX_AGE_NB_A": OSError("off"),
                                 "UNE_TUNE_SEX_AGE_NB_A": OSError("off"),
                                 "EAP_TEAP_SEX_AGE_NB_A": OSError("off"),
                                 "POP_XWAP_SEX_AGE_NB_A": OSError("off")})
        # CHANGED (2026-10-03, compare): one "yes" (the lookup question is
        # gone), and the flag line is the last line; the test asserted a blank
        # line after it. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        found, held = self.start("yes", opener=opener)
        answered = held.lines.index(bt.FETCH_PROMPT + "yes")
        self.assertEqual("flag  " + bt.FETCH_FAILED, held.lines[answered + 1])
        self.assertEqual(answered + 2, len(held.lines))
        self.assertTrue(found.lookups)
        # The weight card then says that the population is missing, and the
        # next run asks again.
        self.assertTrue(bt.needs_fetch(self.survey))

    def test_a_fetch_with_some_failed_requests_is_one_flag_line(self):
        opener = Opener(wdi=FULL_FETCH.wdi,
                        ilostat={"UNE_DEAP_SEX_AGE_RT_A": OSError("off")})
        _found, held = self.start("yes", opener=opener)
        answered = held.lines.index(bt.FETCH_PROMPT + "yes")
        # The 3 requests of the unemployment rates (total, male, female)
        # fail; the 3 other ILOSTAT requests and the WDI request answer.
        # CHANGED (2026-10-03, compare): the flag line is the last line; the
        # test asserted a blank line after it, the line of the lookup
        # question that is gone. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        # CHANGED (2026-10-04, code compare): the fetch also sends the 4
        # requests of the stored series, which answer, so the line counts 11
        # web requests. It said "3 of 7". Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): the empstat series of
        # ILOSTAT gets a request of its own, which answers, so the line counts
        # 12 web requests. It said "3 of 11". Owner, 2026-10-08: "why ILOStat
        # estimates only showing paid employee, how about self-employed,
        # etc???".
        # CHANGED (2026-10-25, benchmark counts): the stored series send 2 more
        # requests (the lstatus counts), which answer, so the line counts 14
        # web requests. It said "3 of 12".
        # CHANGED (2026-11-14, industry counts): the industry series of
        # ILOSTAT sends 1 more request in code form, so the line counts 15 web
        # requests. It said "3 of 14".
        self.assertEqual(["flag  benchmark fetch: population of 2024, WDI 1 of 9, "
                          "ILOSTAT 0 of 11, 3 of 15 web requests failed"],
                         held.lines[answered + 1:])

    # Added (2026-10-03, benchmarks finish, item 2). When every request of the
    # fetch failed, for example because each answer was an HTML page, the
    # line said "no WDI population within 5 years of 2024, WDI 0 of 9, ILOSTAT
    # 0 of 11". It must say that the requests failed. The owner's go-ahead:
    # "we need to give the agent a WDI agent tool" and "I want this all done
    # over night". The page is invented.
    def test_answers_that_are_not_the_data_print_the_failed_line(self):
        found, held = self.start("yes", opener=lambda _url: HTML_PAGE)
        answered = held.lines.index(bt.FETCH_PROMPT + "yes")
        # CHANGED (2026-10-03, compare): the flag line is the last line; the
        # test asserted a blank line after it, the line of the lookup
        # question that is gone. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        self.assertEqual(["flag  " + bt.FETCH_FAILED], held.lines[answered + 1:])
        self.assertNotIn("no WDI population", "\n".join(held.lines))
        self.assertIsNotNone(found, "the run goes on")
        self.assertTrue(bt.needs_fetch(self.survey))
        # The other direction: real answers with no value keep the line of
        # the "no value" case.
        bt.clear()
        _found, held = self.start("yes", "no", opener=Opener())
        answered = held.lines.index(bt.FETCH_PROMPT + "yes")
        self.assertEqual("flag  benchmark fetch: no WDI population within 5 years of "
                         "2024, WDI 0 of 9, ILOSTAT 0 of 11. The weight card shows no "
                         "population.", held.lines[answered + 1])

    def test_a_failed_wdi_request_is_named_in_the_no_population_line(self):
        # The WDI request answers an HTML page, and the ILOSTAT requests
        # answer real empty data. The missing population comes from a failed
        # request, so the line says so.
        def opener(url):
            return HTML_PAGE if "worldbank" in url else Opener()(url)

        _found, held = self.start("yes", "no", opener=opener)
        answered = held.lines.index(bt.FETCH_PROMPT + "yes")
        # CHANGED (2026-10-03, ilopop): the fetch also asks ILOSTAT for the
        # population aged 15+ and the children aged 0 to 14, and both answer
        # with no row, so the line counts 9 web requests. It said "1 of 7".
        # Owner, 2026-10-03, on the offer "When the WDI data service fails, as
        # it did today, the run would take the population from ILOSTAT
        # instead": "Yes. take it from ILOSTAT".
        # CHANGED (2026-10-04, code compare): the fetch also sends the 4
        # requests of the stored series, which answer with no row, so the line
        # counts 13 web requests. It said "1 of 9". Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): the empstat series of
        # ILOSTAT gets a request of its own, which answers with no row, so the
        # line counts 14 web requests. It said "1 of 13". Owner, 2026-10-08:
        # "how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): the stored series send 2 more
        # requests (the lstatus counts), which answer with no row, so the line
        # counts 16 web requests. It said "1 of 14".
        # CHANGED (2026-11-14, industry counts): the industry series of
        # ILOSTAT sends 1 more request in code form, so the line counts 17 web
        # requests. It said "1 of 16".
        self.assertEqual("flag  benchmark fetch: no WDI population within 5 years of "
                         "2024, WDI 0 of 9, ILOSTAT 0 of 11, 1 of 17 web requests "
                         "failed. The weight card shows no population.",
                         held.lines[answered + 1])

    def test_a_population_of_another_year_names_it(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2022, 3_000_000.0)]})
        _found, held = self.start("yes", "no", opener=opener)
        self.assertIn("benchmark fetch: population of 2022 (WDI 2022, 2 years "
                      "before the survey), WDI 0 of 9, ILOSTAT 0 of 11",
                      "\n".join(held.lines))

    def test_no_population_within_5_years_is_one_flag_line(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2015, 3_000_000.0)],
                             "SL.UEM.TOTL.ZS": [(2024, 9.0)]})
        _found, held = self.start("yes", "no", opener=opener)
        self.assertIn("flag  benchmark fetch: no WDI population within 5 years of "
                      "2024, WDI 1 of 9, ILOSTAT 0 of 11. The weight card shows no "
                      "population.", held.lines)

    def test_a_cache_with_the_population_asks_no_fetch_question(self):
        self.cache.parent.mkdir(parents=True)
        # CHANGED (2026-10-04, code compare): the planted cache also holds the
        # block of the stored series, as a fetch since 2026-10-04 writes it. A
        # cache with no block asks the fetch question again
        # (test_stored_compare.TheFetchQuestionTests). The assertions do not
        # change. Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        self.cache.write_text(json.dumps({"year": 2024, "sources": {"wdi": {
            "values": {"SP.POP.TOTL": 3.0}}}, "shortlist": {"series": {}}}),
            encoding="utf-8")
        found, held = self.start("yes", opener=no_web)
        # CHANGED (2026-10-03, compare): the start asks nothing at all; the
        # test asserted that it asked the lookup question only. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        self.assertEqual([], held.asked)
        self.assertTrue(found.lookups)
        # The other direction: a cache with no population asks again.
        self.cache.write_text(json.dumps({"sources": {}}), encoding="utf-8")
        _found, held = self.start("no", opener=no_web)
        self.assertEqual([bt.FETCH_PROMPT], held.asked)

    def test_the_lookups_need_no_answer(self):
        # CHANGED (2026-10-03, compare): the lookup question is gone, so every
        # start allows the lookups and asks only the fetch question. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        # The test was test_the_look_up_answer: "y", "YES" and an empty line
        # then "yes" allowed them, and "n", "sure" and the end of input did
        # not. Those answers now go nowhere.
        for answers in (("no",), ("no", "n"), ("no", "y"), ()):
            with self.subTest(answers=answers):
                bt.clear()
                found, held = self.start(*answers, opener=no_web)
                self.assertTrue(found.lookups)
                self.assertEqual([bt.FETCH_PROMPT], held.asked)

    def test_a_failed_request_asks_the_fetch_question_again(self):
        # Added (2026-10-03, compare). Owner, 2026-10-03: "when i did the
        # --fresh, the question of fetching the bencharm rates and population
        # was not asked". (C) A fetch with the population and 3 failed
        # ILOSTAT requests (the unemployment rates, total, male and female):
        # the next start asks the fetch question again.
        opener = Opener(wdi=FULL_FETCH.wdi,
                        ilostat={"UNE_DEAP_SEX_AGE_RT_A": OSError("502")})
        self.start("yes", opener=opener)
        cache = benchmarks.read_cache(self.cache)
        self.assertTrue(benchmarks.holds_population(cache))
        self.assertEqual(3, benchmarks.failed_requests(cache))
        self.assertTrue(bt.needs_fetch(self.survey))
        bt.clear()
        _found, held = self.start("no", opener=no_web)
        self.assertEqual([bt.FETCH_PROMPT], held.asked)
        # (W) A fetch whose requests all answer, some with no value, asks no
        # question next time.
        bt.clear()
        self.start("yes", opener=Opener(wdi=FULL_FETCH.wdi,
                                        ilostat=FULL_FETCH.ilostat))
        self.assertEqual(0, benchmarks.failed_requests(benchmarks.read_cache(self.cache)))
        self.assertFalse(bt.needs_fetch(self.survey))
        # (W) An API refusal (a retired id) is an answer, not a failure. The
        # cache goes first, so the start asks the fetch question and fetches.
        bt.clear()
        self.cache.unlink()
        refusal = ValueError("the ILOSTAT API refused the request: invalid dataset")
        opener = Opener(wdi=FULL_FETCH.wdi, ilostat={"EMP_TEMP_SEX_INS_NB_A": refusal})
        self.start("yes", opener=opener)
        self.assertTrue(any("EMP_TEMP_SEX_INS_NB_A" in url for url in opener.urls))
        cache = benchmarks.read_cache(self.cache)
        self.assertTrue(benchmarks.holds_population(cache))
        self.assertEqual(0, benchmarks.failed_requests(cache))
        self.assertFalse(bt.needs_fetch(self.survey))

    def test_a_folder_name_that_does_not_split_asks_nothing(self):
        other = Path(self._tmp.name) / "not a survey"
        other.mkdir()
        held = Lines("yes", "yes")
        self.assertIsNone(bt.start(other, held.screen, opener=no_web))
        self.assertEqual([], held.asked)
        self.assertEqual(1, len(held.lines))
        self.assertTrue(held.lines[0].startswith("No benchmark fetch: the folder name"))


class ThePlanRowTests(unittest.TestCase):
    """Brief item 1: the row "benchmark fetch" is done only when the file
    holds the values."""

    def test_the_row_needs_the_population(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = survey_folder(tmp)
            cache = benchmarks.cache_path(survey)
            self.assertFalse(plan_page.benchmarks_hold_values(survey))
            cache.parent.mkdir(parents=True)
            for body, done in (({"sources": {}}, False),
                               ({"sources": {"wdi": {"values": {"SP.POP.TOTL": None}}}},
                                False),
                               ({"sources": {"wdi": {"values": {"SP.POP.TOTL": 5.0}}}},
                                True)):
                with self.subTest(body=body):
                    cache.write_text(json.dumps(body), encoding="utf-8")
                    self.assertEqual(done, plan_page.benchmarks_hold_values(survey))
            cache.write_text("{ broken", encoding="utf-8")
            self.assertFalse(plan_page.benchmarks_hold_values(survey))


# ---------------------------------------------------------------------------
# lookup_benchmark (brief items 3 and 7)
# ---------------------------------------------------------------------------


class TheLookupToolTests(unittest.TestCase):
    """The test list of item 7: exact year; nearest year after; nearest year
    before; another series; nothing (one line, zero further calls); the
    budget stops at 3; the cache answers a repeat with no web call."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name) / "Work" / "harmonization"
        self.folder.mkdir(parents=True)

    def tools(self, opener, *, variables=("weight", "lstatus"), lookups=True):
        found = bt.RunContext(survey=Path(self._tmp.name), folder=self.folder,
                              country="TST", year=2024, lookups=lookups,
                              opener=opener)
        return bt.SessionBenchmarks(found, variables=variables)

    def call(self, tools, indicator, variable="weight", **options):
        reply, key = tools.dispatch(bt.LOOKUP_TOOL, {
            "variable": variable, "indicator": indicator, **options})
        return json.loads(reply), key

    def test_the_exact_year(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2024, 9.0), (2023, 8.0)]})
        reply, key = self.call(self.tools(opener), "SP.POP.TOTL")
        self.assertEqual(("found", 9.0, 2024), (reply["status"], reply["value"],
                                                reply["year"]))
        self.assertIsNone(reply["note"])
        self.assertEqual(2, reply["lookups_left"])
        self.assertIsNotNone(key)

    def test_the_nearest_year_after(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2025, 9.0), (2021, 8.0)]})
        reply, _key = self.call(self.tools(opener), "SP.POP.TOTL")
        self.assertEqual((9.0, 2025, "WDI 2025, 1 year after the survey"),
                         (reply["value"], reply["year"], reply["note"]))

    def test_the_nearest_year_before(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2021, 8.0)]})
        reply, _key = self.call(self.tools(opener), "SP.POP.TOTL")
        self.assertEqual("WDI 2021, 3 years before the survey", reply["note"])

    def test_another_series(self):
        opener = Opener(wdi={"SL.UEM.TOTL.ZS": [(2012, 9.0)]},
                        ilostat={"UNE_DEAP_SEX_AGE_RT_A": [(2023, 7.5)]})
        tools = self.tools(opener, variables=("lstatus",))
        reply, _key = self.call(tools, "SL.UEM.TOTL.ZS", variable="lstatus")
        self.assertEqual(("found", "ILOSTAT", 7.5, 2023, "SL.UEM.TOTL.ZS"),
                         (reply["status"], reply["source"], reply["value"],
                          reply["year"], reply["instead_of"]))
        self.assertEqual("ILOSTAT 2023, 1 year before the survey", reply["note"])
        self.assertEqual(2, len(opener.urls))
        self.assertEqual(1, reply["lookups_left"])

    def test_nothing_gives_one_line_and_zero_further_calls(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2010, 9.0)]})
        tools = self.tools(opener)
        reply, key = self.call(tools, "SP.POP.TOTL")
        self.assertEqual({"status": "none", "line": "no benchmark available for "
                          "total population", "tried": ["SP.POP.TOTL"],
                          "lookups_left": 2}, reply)
        self.assertIsNotNone(key)
        reply, key = self.call(tools, "SP.POP.TOTL")
        self.assertEqual({"status": "refused", "reason": "no benchmark available for "
                          "total population; continue without it"}, reply)
        self.assertIsNone(key)
        self.assertEqual(1, len(opener.urls))

    def test_the_budget_stops_at_3(self):
        opener = Opener()
        tools = self.tools(opener)
        for indicator in ("SP.POP.TOTL", "SP.POP.1564.TO", "SP.POP.65UP.TO"):
            reply, _key = self.call(tools, indicator)
            self.assertEqual("none", reply["status"])
        reply, key = self.call(tools, "SL.TLF.CACT.ZS")
        self.assertEqual({"status": "refused", "reason": bt.NO_BENCHMARK}, reply)
        self.assertIsNone(key)
        self.assertEqual(3, len(opener.urls))
        # The budget is per variable: lstatus still has its 3 lookups.
        reply, _key = self.call(tools, "SL.TLF.CACT.ZS", variable="lstatus")
        self.assertEqual("none", reply["status"])

    def test_the_budget_stops_the_other_series_too(self):
        opener = Opener()
        tools = self.tools(opener, variables=("lstatus",))
        self.call(tools, "SP.POP.TOTL", variable="lstatus")
        self.call(tools, "SP.POP.1564.TO", variable="lstatus")
        reply, key = self.call(tools, "SL.UEM.TOTL.ZS", variable="lstatus")
        self.assertEqual({"status": "refused", "reason": bt.NO_BENCHMARK}, reply)
        self.assertIsNotNone(key, "the call made one lookup before the budget")
        self.assertEqual(3, len(opener.urls))

    def test_a_found_value_and_the_budget(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2024, 9.0)]})
        tools = self.tools(opener)
        for _ in range(3):
            self.call(tools, "SP.POP.TOTL")
        reply, _key = self.call(tools, "SP.POP.TOTL")
        self.assertEqual("The 3 lookups of weight are used. Continue with the "
                         "values found.", reply["reason"])

    def test_the_cache_answers_a_repeat_with_no_web_call(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2024, 9.0)], "SP.URB.TOTL": [(2001, 1.0)]})
        tools = self.tools(opener)
        self.call(tools, "SP.POP.TOTL")
        self.call(tools, "SP.URB.TOTL")
        # A later run: a new session with an opener that refuses every call.
        again = self.tools(no_web)
        reply, _key = self.call(again, "SP.POP.TOTL")
        self.assertEqual(("found", 9.0), (reply["status"], reply["value"]))
        reply, _key = self.call(again, "SP.URB.TOTL")
        self.assertEqual("none", reply["status"])

    def test_an_unknown_id_and_a_failed_call_give_one_plain_refusal(self):
        tools = self.tools(no_web)
        reply, key = self.call(tools, "pop; DROP TABLE")
        self.assertEqual("refused", reply["status"])
        self.assertIn("is not a known indicator", reply["reason"])
        self.assertIsNone(key)
        def refusing(_url):
            return json.dumps([{"message": [{"value": "not valid"}]}])

        reply, key = self.call(self.tools(refusing), "NOT.AN.ID")
        self.assertIn("NOT.AN.ID is not a known indicator", reply["reason"])
        self.assertIsNone(key)
        failing = Opener(wdi={"SP.POP.TOTL": OSError("the network is off")})
        reply, key = self.call(self.tools(failing), "SP.POP.TOTL")
        self.assertEqual("The lookup of SP.POP.TOTL failed (OSError). Continue "
                         "without it.", reply["reason"])
        self.assertIsNone(key)

    def test_an_ilostat_answer_that_is_not_the_data_is_a_plain_failure(self):
        # Added (2026-10-03, benchmarks finish, item 1). An HTML answer of
        # rplumber.ilo.org was saved as "none", so a later run with a working
        # network never asked again. The owner's go-ahead: "we need to give
        # the agent a WDI agent tool" and "I want this all done over night".
        reply, key = self.call(self.tools(lambda _url: HTML_PAGE),
                               "ILOSTAT:unemployment_rate", variable="lstatus")
        self.assertEqual({"status": "refused", "reason": "The lookup of "
                          "ILOSTAT:unemployment_rate failed (ValueError). Continue "
                          "without it."}, reply)
        self.assertIsNone(key)
        # The other direction: a later run with a working network asks again.
        opener = Opener(ilostat={"UNE_DEAP_SEX_AGE_RT_A": [(2024, 6.5)]})
        reply, _key = self.call(self.tools(opener), "ILOSTAT:unemployment_rate",
                                variable="lstatus")
        self.assertEqual(("found", 6.5), (reply["status"], reply["value"]))
        self.assertEqual(1, len(opener.urls))

    def test_the_variable_and_the_year_are_checked(self):
        tools = self.tools(no_web)
        reply, _key = self.call(tools, "SP.POP.TOTL", variable="age")
        self.assertEqual("Name a variable of this session: weight, lstatus.",
                         reply["reason"])
        for year in (1900, 2018, 2030, "2024", True, 2024.5):
            with self.subTest(year=year):
                reply, _key = self.call(tools, "SP.POP.TOTL", year=year)
                self.assertEqual("The year must be a whole number from 2019 to 2029 (at "
                                 "most 5 years from the survey year), or left out.",
                                 reply["reason"])

    def test_an_asked_year_never_gives_a_value_more_than_5_years_away(self):
        # The asked year 2021 moves the window to 2016-2026; the only value,
        # of 2017, is 7 years before the survey, so it is not used.
        opener = Opener(wdi={"SP.POP.TOTL": [(2017, 8.0)]})
        reply, _key = self.call(self.tools(opener), "SP.POP.TOTL", year=2021)
        self.assertEqual("none", reply["status"])
        # The other direction: a value of 2020 is used for the asked year
        # 2022 (a new key of the cache).
        opener = Opener(wdi={"SP.POP.TOTL": [(2020, 8.0)]})
        reply, _key = self.call(self.tools(opener), "SP.POP.TOTL", year=2022)
        self.assertEqual(("found", 2020), (reply["status"], reply["year"]))

    def test_the_educat7_thresholds(self):
        # Owner addition 5: "Compare only the thresholds that match the GLD
        # categories (upper secondary complete = educat7 >= 5); show the
        # others as "not comparable"."
        opener = Opener(wdi={"SE.SEC.CUAT.UP.ZS": [(2024, 61.0)],
                             "SE.PRM.CUAT.ZS": [(2024, 90.0)],
                             "SE.SEC.CUAT.LO.ZS": [(2024, 75.0)]})
        tools = self.tools(opener, variables=("educat7",))
        upper, _key = self.call(tools, "SE.SEC.CUAT.UP.ZS", variable="educat7")
        self.assertEqual((True, {"at_least": 5}, 25),
                         (upper["comparable"], upper["grouping"], upper["age_min"]))
        primary, _key = self.call(tools, "SE.PRM.CUAT.ZS", variable="educat7")
        self.assertEqual({"at_least": 3}, primary["grouping"])
        lower, _key = self.call(tools, "SE.SEC.CUAT.LO.ZS", variable="educat7")
        self.assertFalse(lower["comparable"])
        self.assertNotIn("grouping", lower)
        # With no store and no report, educat7 gets the lookup tool only.
        # CHANGED (2026-10-03, compare): and the two search tools, which come
        # with the lookups. Owner, 2026-10-03: "Yes, we need that, not just
        # for ILOSTAT, but also for WDI"; brief item 1: "Search tools, so an
        # agent can find a series". The list was [lookup_benchmark]. It is
        # still the exact list: no shares tool and no report tool.
        # CHANGED (2026-11-04, benchmark weights): the weighted share tool
        # comes last with the lookups. Owner, 2026-11-04: "Just do the one
        # weighted share tool for the agents."
        self.assertEqual([bt.LOOKUP_TOOL, bt.SEARCH_ILOSTAT_TOOL, bt.SEARCH_WDI_TOOL,
                          bt.WEIGHTED_TOOL],
                         [tool["name"] for tool in tools.schemas()])

    def test_the_official_report_in_the_document_list(self):
        class Documents:
            facts = (
                {"document_id": "technical-a", "file": "GEO_2024_LFS_AR-Main.pdf",
                 "folder": "Technical"},
                {"document_id": "technical-b", "file": "annual.pdf",
                 "folder": "Technical", "type": "annual_report"},
                {"document_id": "technical-c", "file": "q.pdf", "folder": "Technical",
                 "type": "quarterly_report"},
                {"document_id": "technical-d", "file": "codebook.pdf",
                 "folder": "Technical", "type": "codebook"},
                {"document_id": "labor-form", "file": "GEO_2024_LFS_QR-Form.pdf",
                 "folder": "Questionnaires", "type": "annual_report"})
        self.assertEqual({"technical-a": "GEO_2024_LFS_AR-Main.pdf",
                          "technical-b": "annual.pdf", "technical-c": "q.pdf"},
                         bt.report_documents(Documents()))
        self.assertEqual({}, bt.report_documents(None))

    def test_no_lookup_tool_without_the_yes(self):
        # CHANGED (2026-10-03, compare): a yes also gives the two search
        # tools. Owner, 2026-10-03: "Yes, we need that, not just for ILOSTAT,
        # but also for WDI"; brief item 1: "Search tools, so an agent can
        # find a series". The list was [lookup_benchmark]. A no still gives
        # no tool (the next assertion).
        # CHANGED (2026-11-04, benchmark weights): and the weighted share
        # tool, last. A no gives no weighted share tool either.
        self.assertEqual([bt.LOOKUP_TOOL, bt.SEARCH_ILOSTAT_TOOL, bt.SEARCH_WDI_TOOL,
                          bt.WEIGHTED_TOOL],
                         [tool["name"] for tool in self.tools(no_web).schemas()])
        self.assertEqual([], self.tools(no_web, lookups=False).schemas())
        reply, _key = self.call(self.tools(no_web, lookups=False), "SP.POP.TOTL")
        self.assertEqual("refused", reply["status"])


# ---------------------------------------------------------------------------
# the tools in the sessions
# ---------------------------------------------------------------------------


def register(case, *, lookups=True, opener=no_web, store=None):
    found = bt.register(bt.RunContext(
        survey=case.root, folder=case.root / "Work" / "harmonization",
        country="TST", year=2024, lookups=lookups, opener=opener, store=store))
    case.addCleanup(bt.clear)
    return found


class TheSessionTests(docs.DocCase):
    """The fill and the lstatus session get lookup_benchmark only after the
    yes of the run."""

    batches = 0

    def fill(self, requests, **options):
        runners = []
        self.batches += 1
        result = section_session.run_section_fill(
            self.root, self.build(), section="GEO", variables=list(geo.GEO),
            find=geo.good_find(), batch_id=f"b{self.batches}",
            runner_factory=docs.factory(runners, requests), **options)
        return result, runners[0]

    def test_the_fill_gets_the_tool_and_its_prompt_passage(self):
        opener = Opener(wdi={"SP.POP.TOTL": [(2024, 9.0)]})
        register(self, opener=opener)
        lookup = (bt.LOOKUP_TOOL, {"variable": "urban", "indicator": "SP.POP.TOTL"})
        _result, runner = self.fill([[lookup], [lookup], docs.PROFILES])
        self.assertIn(bt.LOOKUP_TOOL, docs.tools_of(runner))
        self.assertIn("Use `lookup_benchmark` when a published number helps",
                      runner.system)
        self.assertEqual("found", runner.replies[0][0]["status"])
        # The repeat comes from the cache: no web call, and no progress.
        self.assertEqual(1, len(opener.urls))
        self.assertEqual("found", runner.replies[1][0]["status"])

    def test_a_lookup_counts_as_progress_once(self):
        # The first lookup is progress; each repeat is no progress, so the
        # fill stops after 3 repeats (MAX_CONSECUTIVE_NO_PROGRESS).
        register(self, opener=Opener(wdi={"SP.POP.TOTL": [(2024, 9.0)]}))
        lookup = (bt.LOOKUP_TOOL, {"variable": "urban", "indicator": "SP.POP.TOTL"})
        result, runner = self.fill([[lookup]] * 6)
        self.assertEqual(1 + section_session.MAX_CONSECUTIVE_NO_PROGRESS,
                         runner.requests)
        self.assertEqual("no_progress", result.stop)
        # The other direction: new lookups are progress each time.
        register(self, opener=Opener(wdi={"SP.POP.TOTL": [(2024, 9.0)]}))
        _result, runner = self.fill([
            [(bt.LOOKUP_TOOL, {"variable": "urban", "indicator": name})]
            for name in ("SP.POP.TOTL", "SP.POP.1564.TO", "SP.POP.65UP.TO",
                         "SP.URB.TOTL")])
        self.assertEqual(4, runner.requests)

    def test_no_tool_without_the_run_or_after_a_no(self):
        # (C) A direct call: no context, so no tool and no passage.
        _result, runner = self.fill([docs.PROFILES])
        self.assertNotIn(bt.LOOKUP_TOOL, docs.tools_of(runner))
        self.assertNotIn("lookup_benchmark", runner.system)
        # (C) A no to the look-up question leaves the tool out.
        register(self, lookups=False)
        _result, runner = self.fill([[(bt.LOOKUP_TOOL, {
            "variable": "urban", "indicator": "SP.POP.TOTL"})]])
        self.assertNotIn(bt.LOOKUP_TOOL, docs.tools_of(runner))
        self.assertEqual("refused", runner.replies[0][0]["status"])
        self.assertIn("This session does not offer that tool",
                      runner.replies[0][0]["reason"])


class TheFrontDoorTests(unittest.TestCase):
    """The GEO run through harmonize.run: the start check asks the two
    benchmark questions, and the fill and the [s] conversation get the
    lookup tool after a yes (the find does not)."""

    QUESTION = "What is the population of the country?"

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        bt.clear()
        self.addCleanup(bt.clear)
        self.opener = Opener(wdi={"SP.POP.TOTL": [(2024, 9.0)]})
        patch = mock.patch.object(bt, "OPENER", self.opener)
        patch.start()
        self.addCleanup(patch.stop)

    def run_geo(self, *answers):
        script = run_tests.Script()
        script.talk_with = lambda opening, first: [(bt.LOOKUP_TOOL, {
            "variable": "subnatid1", "indicator": "SP.POP.TOTL"})]
        tools: list[tuple[str, list[str]]] = []

        def factory(provider, system, offered, dispatch, *, observer=None):
            runner = script.factory(provider, system, offered, dispatch,
                                    observer=observer)
            tools.append((runner, [tool["name"] for tool in offered]))
            return runner

        ask, lines = self.case.answers(*answers)
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=factory):
            code = harmonize.run(
                self.case.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="GEO"),
                section="GEO")
        kinds = {}
        for runner, names in tools:
            kinds.setdefault(runner.record.get("kind"), names)
        return code, lines, script, kinds

    def test_a_yes_gives_the_fill_and_the_conversation_the_tool(self):
        # CHANGED (2026-10-03, compare): the lookup question is gone, so its
        # "yes" is gone from the answers, and the test asserts that no lookup
        # question comes; it asserted the line of the question with its yes.
        # Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        code, lines, script, kinds = self.run_geo(
            "yes", "yes", "no", "s", self.QUESTION, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(bt.FETCH_PROMPT + "no", lines)
        self.assertIn(bt.FETCH_NO, lines)
        self.assertNotIn("may look up", text)
        self.assertNotIn(bt.LOOKUP_TOOL, kinds["section_find_task"])
        self.assertIn(bt.LOOKUP_TOOL, kinds["section_fill_task"])
        self.assertIn(bt.LOOKUP_TOOL, kinds["card_conversation_task"])
        talk = next(item for item in script.sessions
                    if item.get("kind") == "card_conversation_task")
        self.assertEqual(("found", 9.0), (talk["replies"][0]["status"],
                                          talk["replies"][0]["value"]))
        self.assertEqual(1, len(self.opener.urls))
        # The fetch question got a no, so no benchmark fetch ran.
        self.assertNotIn("SL.UEM.TOTL.ZS", " ".join(self.opener.urls))

    def test_no_run_context_leaves_the_tool_out_of_every_session(self):
        # CHANGED (2026-10-03, compare): a run can no longer say no to the
        # lookups, because the lookup question is gone. Owner, 2026-10-03: "ok pls remove the part where it asys "agents
        # may look up WDI and ILOSTAT values for GHA" we dont care no need
        # for permission".
        # The test was test_a_no_leaves_the_tool_out_of_every_session, with a
        # "no" to the question. It now runs the same GEO run with no run
        # context (start gives none): every session is without the tool, and
        # the conversation's call is refused with no web call, as before.
        with mock.patch.object(bt, "start", lambda *_args, **_kwargs: None):
            code, lines, script, kinds = self.run_geo(
                "yes", "yes", "s", self.QUESTION, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        for kind, names in kinds.items():
            with self.subTest(kind=kind):
                self.assertNotIn(bt.LOOKUP_TOOL, names)
        talk = next(item for item in script.sessions
                    if item.get("kind") == "card_conversation_task")
        self.assertEqual("refused", talk["replies"][0]["status"])
        self.assertEqual([], self.opener.urls)


class TheLstatusSessionTests(run_fx.RunCase):
    """The lstatus agent of the LS fill on the invented survey of the whole
    run.

    CHANGED (2026-10-05, option B): the lstatus specialist session and its
    prompt are gone. lstatus is in the normal LS fill, and the fill gets the
    benchmark tools of a run. The tests built the lstatus session of the
    SectionSessionCase fixture and read its prompt (PROMPT); they now run one
    LS fill batch of lstatus and read the fill prompt. Its benchmark passage
    names "the variable that the value checks"; the specialist passage said
    "Name lstatus as the variable." Owner addition 3 (2026-10-02): "The fill,
    the lstatus session and the [s] conversation get the tool." The owner
    asked on 2026-10-05 to "move lstatus onto the normal LS fill with the
    coming routes"."""

    def fill(self, requests):
        build = section_run._load_or_build_payload(self.survey, section="LS")
        shared = json.loads(Path(build.shared_path).read_text(encoding="utf-8"))
        document = shared["questionnaires"]["documents"][0]["id"]
        found = qx.find_from_extract(self.survey, build,
                                     run_fx.extract(document), section="LS",
                                     extract_revision="1" * 64)
        runners = []
        section_session.run_section_fill(
            self.survey, build, section="LS", variables=["lstatus"],
            find=found, runner_factory=docs.factory(runners, requests),
            column_index=True)
        return runners[0]

    def register(self, opener):
        bt.register(bt.RunContext(
            survey=self.survey, folder=self.work, country="TST", year=2024,
            lookups=True, opener=opener, store=None))
        self.addCleanup(bt.clear)

    def test_the_lstatus_session_gets_the_tool(self):
        self.register(Opener(ilostat={"UNE_DEAP_SEX_AGE_RT_A": [(2024, 6.5)]}))
        runner = self.fill([[(bt.LOOKUP_TOOL, {
            "variable": "lstatus", "indicator": "ILOSTAT:unemployment_rate"})]])
        names = [tool["name"] for tool in runner.tools]
        self.assertIn(bt.LOOKUP_TOOL, names)
        self.assertLess(names.index(bt.LOOKUP_TOOL),
                        names.index("submit_variable_proposal"))
        reply = runner.replies[0][0]
        self.assertEqual(("found", 6.5), (reply["status"], reply["value"]))
        self.assertIn("Name the variable that the value checks.",
                      " ".join(runner.system.split()))

    def test_no_tool_without_the_run(self):
        runner = self.fill([[(bt.LOOKUP_TOOL, {
            "variable": "lstatus", "indicator": "ILOSTAT:unemployment_rate"})]])
        self.assertNotIn(bt.LOOKUP_TOOL, docs.tools_of(runner))
        self.assertNotIn("lookup_benchmark", runner.system)
        self.assertEqual("refused", runner.replies[0][0]["status"])

    def test_the_prompts_without_the_tools_are_as_before(self):
        # The passages are marked, so a session with no benchmark tool sees
        # the prompt text of before: one blank line between the paragraphs.
        for path in (section_session.FILL_PROMPT, section_session.GENERIC_PROMPT):
            with self.subTest(prompt=path.name):
                bare = section_session.prompt_for_tools(
                    path.read_text(encoding="utf-8"), [])
                for name in bt.TOOL_NAMES:
                    self.assertNotIn(name, bare)
                self.assertNotIn("\n\n\n", bare)


# ---------------------------------------------------------------------------
# compute_shares, the official report and the card (brief items 5 and 6)
# ---------------------------------------------------------------------------

# The invented comparison of urban for these tests: code 1 is urban.
URBAN = {"codes": (0, 1), "indicators": {
    "SP.URB.TOTL.IN.ZS": {"at_least": 1, "age_min": 0, "words": "urban = 1"}}}
URBAN_SE = {"codes": (0, 1), "indicators": {
    "SE.SEC.CUAT.UP.ZS": {"at_least": 1, "age_min": 25, "words": "urban = 1"}}}
CODING = {"source_id": "Urban_Rural", "mapping": [
    {"source_codes": [1], "target": 1}, {"source_codes": [2], "target": 0}]}
REPORT = "GEO_2024_LFS_AR-Main.pdf"
TABLE_LINE = "Table 4.2 Urban share of the population aged 0 and over: 62.5 percent"


def columns():
    """40 invented people: 25 urban (weight 2) and 15 rural (weight 1); 10
    of the urban people are aged 10, the others 40."""
    urban = [1] * 25 + [2] * 15
    return {"Urban_Rural": urban}, Store(
        weight=[2.0] * 25 + [1.0] * 15,
        age=[10] * 10 + [40] * 30)


class TheComparisonTests(docs.DocCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(bt.COMPARISONS, {"urban": URBAN})
        patch.start()
        self.addCleanup(patch.stop)
        self.data, self.store = columns()

    def report(self, *, table=True):
        pages = docs.text_pages(4, head="Report")
        if table:
            pages[2] = {"lines": [TABLE_LINE, docs.LONG.format(n=3)]}
        docs.make_pdf(self.technical / REPORT, pages)

    batches = 0

    def fill(self, requests, *, lookups=True, opener=no_web, store=True):
        register(self, lookups=lookups, opener=opener,
                 store=self.store if store else None)
        runners = []
        self.batches += 1
        result = section_session.run_section_fill(
            self.root, self.build(), section="GEO", variables=list(geo.GEO),
            find=geo.good_find(), batch_id=f"b{self.batches}",
            runner_factory=docs.factory(runners, requests),
            column_loader=lambda: self.data)
        return result, runners[0]

    def report_id(self):
        return docs.technical_id(self.documents(), REPORT)

    def comparison(self, result):
        root = Path(result.accepted["urban"].proposal_path).parent
        return bt.read_record(root), root

    SUBMIT = [geo.call("urban", geo.urban_recode()),
              geo.call("subnatid1", geo.subnatid1_recode())]

    def shares(self, **grouping):
        return (bt.SHARES_TOOL, {"variable": "urban", "coding": CODING,
                                 "universe": {"age_min": 0, "age_max": None},
                                 "grouping": grouping or {"at_least": 1}})

    def test_the_weighted_shares_are_percentages_only(self):
        _result, runner = self.fill([[self.shares(), self.shares(categories=True),
                                      (bt.SHARES_TOOL, {
                                          "variable": "urban", "coding": CODING,
                                          "universe": {"age_min": 30, "age_max": None},
                                          "grouping": {"at_least": 1}})],
                                     self.SUBMIT])
        first, second, adults = runner.replies[0]
        # 25 urban people of weight 2 and 15 rural people of weight 1.
        self.assertEqual(round(100 * 50 / 65, 1), first["percent"])
        self.assertEqual({"0": round(100 * 15 / 65, 1), "1": round(100 * 50 / 65, 1)},
                         second["percents"])
        # Aged 30 and over: 15 urban people of weight 2, 15 rural of weight 1.
        self.assertEqual(round(100 * 30 / 45, 1), adults["percent"])
        self.assertEqual({"status", "variable", "universe", "grouping", "weight",
                          "not_mapped_percent", "percent"}, set(first))
        self.assertEqual(0.0, first["not_mapped_percent"])

    def test_the_shares_refuse_what_is_not_a_listed_category(self):
        for coding, words in ((dict(CODING, source_id="hhid"), "not a categorical"),
                              (dict(CODING, source_id="income"), "not a categorical"),
                              ({"source_id": "Urban_Rural", "mapping": [
                                  {"source_codes": [1], "target": 7}]}, "Each target"),
                              ({"source_id": "Urban_Rural", "mapping": [
                                  {"source_codes": [1], "target": 1},
                                  {"source_codes": [1], "target": 0}]}, "one target")):
            with self.subTest(coding=coding):
                _result, runner = self.fill([[(bt.SHARES_TOOL, {
                    "variable": "urban", "coding": coding,
                    "universe": {"age_min": 0}, "grouping": {"at_least": 1}})],
                    self.SUBMIT])
                reply = runner.replies[0][0]
                self.assertEqual("refused", reply["status"])
                self.assertIn(words, reply["reason"])
        # (C) An age group of fewer than 30 people is refused.
        _result, runner = self.fill([[(bt.SHARES_TOOL, {
            "variable": "urban", "coding": CODING, "universe": {"age_min": 5,
                                                                "age_max": 12},
            "grouping": {"at_least": 1}})], self.SUBMIT])
        self.assertIn("fewer than 30 people", runner.replies[0][0]["reason"])

    def test_no_shares_tool_without_the_approved_weight(self):
        _result, runner = self.fill([docs.PROFILES], store=False)
        self.assertNotIn(bt.SHARES_TOOL, docs.tools_of(runner))
        self.assertIn(bt.LOOKUP_TOOL, docs.tools_of(runner))

    def test_no_report_gives_zero_report_calls_and_the_card_says_so(self):
        search = ("search_questionnaire", {"query": "region"})
        result, runner = self.fill([[search], self.SUBMIT], lookups=False)
        tools = docs.tools_of(runner)
        self.assertNotIn(bt.REPORT_TOOL, tools)
        # (C) No report and no look-ups: no comparison step at all.
        self.assertNotIn(bt.SHARES_TOOL, tools)
        self.assertNotIn("compare_with_report", runner.system)
        self.assertNotEqual("refused", runner.replies[0][0].get("status"))
        record, root = self.comparison(result)
        self.assertEqual(("none", 0), (record["report"]["status"],
                                       record["report"]["calls"]))
        lines = bt.card_lines(plan_page.Screen(say=lambda _line: None), root, "urban")
        self.assertIn(bt.NO_REPORT, lines)
        self.assertIn("WDI and ILOSTAT: the lookups are off in this run", lines)

    # The words that send the agent to the report. Owner, 2026-10-02: "if it
    # cannot find the report, then it should not keep looking for it... and
    # stop okay?".
    LOOK_FOR_THE_REPORT = ("comes before WDI",
                           "only when the report gives no figure",
                           "The document list holds the official report",
                           "find its table of educational attainment",
                           "compare_with_report")

    def test_no_report_the_prompt_does_not_send_the_agent_to_a_report(self):
        # No report in the document list, and the look-ups allowed: the fill
        # offers compute_shares without compare_with_report.
        _result, runner = self.fill([self.SUBMIT])
        tools = docs.tools_of(runner)
        self.assertIn(bt.SHARES_TOOL, tools)
        self.assertNotIn(bt.REPORT_TOOL, tools)
        system = " ".join(runner.system.split())
        for words in self.LOOK_FOR_THE_REPORT:
            with self.subTest(words=words):
                self.assertNotIn(words, system)
        self.assertIn("When the document list holds no official report, do not "
                      "search for one.", system)
        self.assertIn("Another threshold is not comparable.", system)
        # The same rendering of the prompt that the verifier made.
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        shown = " ".join(section_session.prompt_for_tools(text, [
            {"name": bt.LOOKUP_TOOL}, {"name": bt.SHARES_TOOL}]).split())
        for words in self.LOOK_FOR_THE_REPORT:
            with self.subTest(rendered=words):
                self.assertNotIn(words, shown)
        # (C) The other direction: with a report listed, the prompt sends
        # the agent to the report before WDI.
        self.report()
        _result, runner = self.fill([self.SUBMIT])
        self.assertIn(bt.REPORT_TOOL, docs.tools_of(runner))
        system = " ".join(runner.system.split())
        for words in self.LOOK_FOR_THE_REPORT:
            with self.subTest(listed=words):
                self.assertIn(words, system)

    def test_a_report_with_no_table_stops_after_3_calls(self):
        self.report(table=False)
        report = self.report_id()
        search = ("search_questionnaire", {"query": "attainment",
                                           "document_ids": [report]})
        pages = ("read_questionnaire_pages", {"document_id": report, "pages": [2]})
        # "Did you" is on the pages of the questionnaire and of the report.
        other = ("search_questionnaire", {"query": "Did you"})
        result, runner = self.fill([[search], [pages],
                                    [("read_questionnaire_pages",
                                      {"document_id": report, "pages": [3]})],
                                    [search, other], self.SUBMIT])
        for index in range(3):
            self.assertNotEqual("refused", runner.replies[index][0].get("status"))
        self.assertEqual({"status": "refused", "reason": (
            f"the table was not found in {REPORT}; continue without the comparison")},
            runner.replies[3][0])
        # A search with no document ids searches the other PDFs only.
        found = runner.replies[3][1]
        self.assertNotEqual("refused", found.get("status"))
        self.assertTrue(found.get("results"))
        self.assertTrue(all(item["document_id"] != report
                            for item in found["results"]))
        record, root = self.comparison(result)
        self.assertEqual(("not_found", 3), (record["report"]["status"],
                                            record["report"]["calls"]))
        lines = bt.card_lines(plan_page.Screen(say=lambda _line: None), root, "urban")
        self.assertIn(f"flag the table was not found in {REPORT}; no comparison with "
                      "the report", lines)

    def test_a_search_of_every_pdf_counts_as_a_call_on_the_report(self):
        self.report(table=False)
        report = self.report_id()
        result, runner = self.fill([[("search_questionnaire", {"query": "Did you"})],
                                    self.SUBMIT])
        self.assertIn(report, {item["document_id"]
                               for item in runner.replies[0][0]["results"]})
        record, _root = self.comparison(result)
        self.assertEqual(("listed", 1), (record["report"]["status"],
                                         record["report"]["calls"]))

    def test_a_report_with_the_table_gives_the_comparison(self):
        self.report()
        report = self.report_id()
        record_call = (bt.REPORT_TOOL, {
            "variable": "urban", "document_id": report, "page": 3,
            "table": "Table 4.2", "age_group": "aged 0 and over", "figure": 62.5,
            "quote": "Urban share of the population aged 0 and over: 62.5 percent",
            "grouping": {"at_least": 1}})
        result, runner = self.fill([
            [("read_questionnaire_pages", {"document_id": report, "pages": [3]})],
            [self.shares()], [record_call], self.SUBMIT])
        reply = runner.replies[2][0]
        self.assertEqual(("recorded", 62.5, 76.9, 14.4),
                         (reply["status"], reply["published"], reply["ours"],
                          reply["gap"]))
        record, root = self.comparison(result)
        self.assertEqual("found", record["report"]["status"])
        lines = bt.card_lines(plan_page.Screen(say=lambda _line: None), root, "urban")
        self.assertIn("report p.3 Table 4.2                2024      62.5    "
                      "76.9    14.4", lines)
        # A gap of more than 10 points is a flag with its numbers.
        self.assertIn("flag a gap of 14.4 points: ours 76.9%, report 62.5% (page 3)",
                      lines)
        self.assertIn("ours: the shares of the proposed coding, with the approved "
                      "weight", lines)

    def test_the_quote_and_the_figure_are_checked(self):
        self.report()
        report = self.report_id()
        base = {"variable": "urban", "document_id": report, "page": 3,
                "table": "Table 4.2", "age_group": "aged 0 and over", "figure": 62.5,
                "quote": "Urban share of the population aged 0 and over: 62.5",
                "grouping": {"at_least": 1}}
        _result, runner = self.fill([[
            (bt.REPORT_TOOL, dict(base, quote="Urban share: 70.1 percent")),
            (bt.REPORT_TOOL, dict(base, page=2)),
            (bt.REPORT_TOOL, dict(base, figure=61.0)),
            (bt.REPORT_TOOL, dict(base, quote="62.5")),
            (bt.REPORT_TOOL, base)], self.SUBMIT])
        first, second, third, fourth, fifth = runner.replies[0]
        self.assertIn("The quote is not on page 3", first["reason"])
        self.assertIn("The quote is not on page 2", second["reason"])
        self.assertEqual("The figure 61 is not in the quote.", third["reason"])
        # (C) A figure alone is no quote of the table.
        self.assertEqual("Quote at least 12 characters of the table, with the words "
                         "around the figure.", fourth["reason"])
        self.assertEqual("recorded", fifth["status"])

    def test_the_wdi_comparison_names_the_year_and_what_is_not_comparable(self):
        opener = Opener(wdi={"SP.URB.TOTL.IN.ZS": [(2021, 60.0)],
                             "SE.SEC.CUAT.LO.ZS": [(2024, 90.0)]})
        result, runner = self.fill([
            [self.shares(), (bt.LOOKUP_TOOL, {"variable": "urban",
                                               "indicator": "SP.URB.TOTL.IN.ZS"}),
             (bt.LOOKUP_TOOL, {"variable": "urban", "indicator": "SE.SEC.CUAT.LO.ZS"})],
            self.SUBMIT], opener=opener)
        _shares, comparable, other = runner.replies[0]
        self.assertTrue(comparable["comparable"])
        self.assertFalse(other["comparable"])
        record, root = self.comparison(result)
        lines = bt.card_lines(plan_page.Screen(say=lambda _line: None), root, "urban")
        self.assertIn("WDI SP.URB.TOTL.IN.ZS               2021      60.0    "
                      "76.9    16.9", lines)
        self.assertIn("  urban = 1, aged 0+, WDI 2021, 3 years before the survey",
                      lines)
        self.assertIn("WDI SE.SEC.CUAT.LO.ZS               2024      90.0       -"
                      "       -  not comparable", lines)
        self.assertIn("flag a gap of 16.9 points: ours 76.9%, WDI 60.0% "
                      "(SP.URB.TOTL.IN.ZS, 2021)", lines)
        self.assertIn(bt.NO_REPORT, lines)
        # CHANGED (2026-10-03, benchmarks finish, item 3): this test now also
        # asserts the words of the line. The line was "no official report in
        # Doc: no comparison", and it showed above the WDI comparison table
        # of this card. Only the comparison with a report is off. Owner,
        # 2026-10-02: "or maybe can it look at the official report to see how
        # they report education rates?"; his go-ahead: "I want this all done
        # over night".
        self.assertIn("no official report in Doc: no comparison with a report", lines)
        self.assertNotIn("no official report in Doc: no comparison", lines)

    def test_a_coding_that_is_not_the_proposal_is_a_flag(self):
        other = {"source_id": "Urban_Rural", "mapping": [
            {"source_codes": [1, 2], "target": 1}]}
        result, _runner = self.fill([[(bt.SHARES_TOOL, {
            "variable": "urban", "coding": other, "universe": {"age_min": 0},
            "grouping": {"at_least": 1}})], self.SUBMIT])
        _record, root = self.comparison(result)
        lines = bt.card_lines(plan_page.Screen(say=lambda _line: None), root, "urban")
        self.assertIn("flag ours: the shares of a coding that is not the proposal "
                      "(Urban_Rural)", lines)

    def test_the_report_comes_before_the_wdi_education_values(self):
        mock.patch.dict(bt.COMPARISONS, {"urban": URBAN_SE}).start()
        self.addCleanup(mock.patch.stopall)
        self.report()
        report = self.report_id()
        opener = Opener(wdi={"SE.SEC.CUAT.UP.ZS": [(2024, 80.0)]})
        lookup = (bt.LOOKUP_TOOL, {"variable": "urban", "indicator": "SE.SEC.CUAT.UP.ZS"})
        _result, runner = self.fill([
            [lookup], [("search_questionnaire", {"query": "attainment",
                                                 "document_ids": [report]})],
            [lookup], self.SUBMIT], opener=opener)
        self.assertIn("Look in the official report first", runner.replies[0][0]["reason"])
        # The other direction: after a call on the report, WDI is allowed.
        self.assertEqual("found", runner.replies[2][0]["status"])
        self.assertEqual(1, len(opener.urls))

    def test_the_compare_block_of_the_card(self):
        # (W) The block shows the lines of comparison.json; (C) an attempt with
        # no comparison.json has no block.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shown: list[str] = []
            screen = plan_page.Screen(say=shown.append)
            proposal_review._compare_block(screen, root, "educat7")
            self.assertEqual([], shown)
            (root / bt.COMPARISON_FILE).write_text(json.dumps({
                "variable": "educat7", "survey_year": 2024, "inputs_missing": [],
                "report": {"status": "none", "documents": [], "calls": 0,
                           "figures": []},
                "lookups": {"allowed": True, "found": [], "none": [
                    "no benchmark available for at least completed upper secondary, "
                    "population 25+ (%)"], "budget_spent": False},
                "shares": []}), encoding="utf-8")
            proposal_review._compare_block(screen, root, "educat7")
            text = "\n".join(shown)
            self.assertIn("COMPARE", text)
            self.assertIn(bt.NO_REPORT, text)
            self.assertIn("no benchmark available for at least completed upper "
                          "secondary", text)
            self.assertTrue(all(len(line) <= proposal_review.LINE_LIMIT
                                for line in shown))


class TheCompareBlockWidthTests(unittest.TestCase):
    def test_a_long_line_folds_within_the_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / bt.COMPARISON_FILE).write_text(json.dumps({
                "variable": "educat7", "survey_year": 2024, "inputs_missing": [],
                "report": {"status": "not_found", "calls": 3, "figures": [],
                           "documents": ["GEO_2024_LFS_AR-Labour-Force-Survey-"
                                         "Annual-Report-2024-Final.pdf"]},
                "lookups": {"allowed": True, "none": [], "budget_spent": False,
                            "found": [{"indicator": "SE.SEC.CUAT.UP.ZS",
                                       "source": "WDI", "value": 61.2, "year": 2021,
                                       "note": "WDI 2021, 3 years before the survey",
                                       "comparable": True, "grouping": {"at_least": 5},
                                       "age_min": 25,
                                       "words": "educat7 >= 5 (secondary complete "
                                                "or more)"}]},
                "shares": [{"key": "at_least 5", "grouping": {"at_least": 5},
                            "universe": {"age_min": 15, "age_max": None},
                            "percent": 45.0, "not_mapped_percent": 1.0,
                            "source_id": "q12", "coding_is_proposal": True}]}),
                encoding="utf-8")
            lines = bt.card_lines(plan_page.Screen(say=lambda _line: None), root,
                                  "educat7")
        self.assertTrue(all(len(line) <= bt.CARD_WIDTH for line in lines), lines)
        text = " ".join(" ".join(lines).split())
        self.assertIn("educat7 >= 5 (secondary complete or more), aged 25+, WDI 2021, "
                      "3 years before the survey, ours aged 15+", text)
        self.assertIn("flag a gap of 16.2 points: ours 45.0%, WDI 61.2% "
                      "(SE.SEC.CUAT.UP.ZS, 2021)", text)
        self.assertIn("the table was not found in GEO_2024_LFS_AR-Labour-Force-"
                      "Survey-Annual-Report-2024-Final.pdf; no comparison with the "
                      "report", text)

    def test_a_long_source_name_wraps_in_its_column(self):
        """Added (2026-11-14). Owner, 2026-11-14: "No text cut please". A long
        report table name and a long lookup name go whole on their own line,
        and the figures follow on the next line. All names are INVENTED."""
        table = "Table 3.2 INVENTED labour force participation rate by sex and age"
        indicator = "INVENTED.LONG.INDICATOR.CODE.NUMBER.TWO"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / bt.COMPARISON_FILE).write_text(json.dumps({
                "variable": "lstatus", "rows": [
                    {"source": "report", "page": 12, "table": table, "year": 2024,
                     "published": 61.5, "ours": 60.2, "gap": -1.3,
                     "pairing": "INVENTED pairing"},
                    {"source": "report", "page": 4, "table": "Table 1", "year": 2024,
                     "published": 50.0, "ours": 51.0, "gap": 1.0,
                     "pairing": "INVENTED pairing"}],
                "lookups": {"allowed": True, "found": [{
                    "indicator": indicator, "source": "WDI", "value": 61.2,
                    "year": 2021, "comparable": False}]}}), encoding="utf-8")
            lines = bt.card_lines(plan_page.Screen(say=lambda _line: None), root,
                                  "lstatus")
        self.assertTrue(all(len(line) <= bt.CARD_WIDTH for line in lines), lines)
        self.assertFalse([line for line in lines if "..." in line], lines)
        text = " ".join(" ".join(lines).split())
        self.assertIn(f"report p.12 {table}", text)
        self.assertIn(f"WDI {indicator}", text)
        after = lines[next(index for index, line in enumerate(lines)
                           if line.startswith("report p.12 ")) + 1]
        self.assertEqual(" " * 34 + "  2024      61.5    60.2    -1.3", after)
        # The other direction: a short name keeps its one row of before.
        short = bt._row("report p.4 Table 1", 2024, 50.0, 51.0, 1.0)
        self.assertEqual(1, len(short))
        self.assertIn(short[0], lines)


class TheWeightCardYearTests(unittest.TestCase):
    """Brief item 2: the weight card names the year of the population when
    it is not the survey year."""

    def test_the_year_line(self):
        self.assertEqual("population of 2022, the latest WDI year: WDI 2022, 2 years "
                         "before the survey",
                         proposal_review.population_year_line("population", 2022, 2024))
        self.assertEqual("population of 2025: WDI 2025, 1 year after the survey",
                         proposal_review.population_year_line("population", 2025,
                                                              "2024"))
        self.assertIsNone(proposal_review.population_year_line("population", 2024,
                                                               2024))


class TheWeightCardOfARunTests(weight_tests.WeightRunCase):
    """The weight card of a SUR run with a population of another year."""

    def plant(self, years):
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / "benchmarks.json").write_text(json.dumps({
            "survey": "TST_2024_LFS", "country": "TST", "year": 2024,
            "sources": {"wdi": {"url": "fixture", "values": {
                "SP.POP.TOTL": 2.75, "SP.POP.1564.TO": 2.0, "SP.POP.65UP.TO": 0.5},
                **({"years": years} if years is not None else {})}}}),
            encoding="utf-8")

    def test_the_card_names_the_year_and_the_gap(self):
        self.plant({"SP.POP.TOTL": 2022, "SP.POP.1564.TO": 2025,
                    "SP.POP.65UP.TO": 2025})
        card, _text = self.run_card()
        numbers = " ".join(weight_tests.numbers_block(card).split())
        self.assertIn("WDI total population 2022 2.75", numbers)
        self.assertIn("population of 2022, the latest WDI year: WDI 2022, 2 years "
                      "before the survey", numbers)
        self.assertIn("WDI population aged 15+ 2025 2.50", numbers)
        self.assertIn("population aged 15+ of 2025: WDI 2025, 1 year after the "
                      "survey", numbers)

    def test_the_survey_year_and_a_cache_from_before_have_no_year_line(self):
        for years in ({"SP.POP.TOTL": 2024, "SP.POP.1564.TO": 2024,
                       "SP.POP.65UP.TO": 2024}, None):
            with self.subTest(years=years):
                self.plant(years)
                card, _text = self.run_card()
                numbers = weight_tests.numbers_block(card)
                self.assertRegex(numbers, r"WDI total population 2024 +2\.75\n")
                self.assertNotIn("the survey", numbers)
                self.setUp()


if __name__ == "__main__":
    unittest.main()
