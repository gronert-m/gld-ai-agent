"""Tests of the year fallback and the lookups of the benchmark module.

Added (2026-10-02, benchmarks). Owner, 2026-10-02: "same thing for WDI if its
not there, then lets say the exact year is not there, then we can benchmark
with other available information". The brief: "(a) the survey year; (b) the
nearest year with a value, before or after the survey year, at most 5 years
away (one request with a date range, not one per year)", "A value more than 5
years away is not used", and "Every answer, a missing one included, is cached
in benchmarks.json, so a later run repeats no lookup."

Every web answer is a fake with the real response shape (measured on
2026-10-02). The whole module runs under a refusing socket, so no test
touches the network. Every number is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import benchmarks  # noqa: E402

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


def wdi_body(rows: list[tuple[str, int, float | None]]) -> str:
    """A WDI answer: [meta, rows]. Each row is (id, year, value)."""
    return json.dumps([
        {"page": 1, "pages": 1, "per_page": 1000, "total": len(rows)},
        [{"indicator": {"id": ind}, "date": str(year), "value": value}
         for ind, year, value in rows]])


HEADER = ('"ref_area.label","source.label","indicator.label","sex.label",'
          '"classif1.label","time","obs_value","obs_status.label",'
          '"note_classif.label","note_indicator.label","note_source.label"')


def ilostat_body(rows: list[tuple[int, float]]) -> str:
    """An ILOSTAT rate answer with a BOM: one row per (year, value)."""
    lines = [f'"Invented","LFS","Unemployment rate","Total","Age: 15+",'
             f'"{year}",{value},,,,""' for year, value in rows]
    return "﻿" + HEADER + "\n" + "\n".join(lines) + "\n"


class Opener:
    """Answers from a dict of (URL part -> body) and records every URL."""

    def __init__(self, answers: dict[str, str]):
        self.answers = answers
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        for part, body in self.answers.items():
            if part in url:
                if isinstance(body, Exception):
                    raise body
                return body
        raise AssertionError(f"unexpected URL: {url}")


class TheNearestYearTests(unittest.TestCase):
    def test_the_survey_year_wins(self):
        self.assertEqual(2024, benchmarks.nearest_year({2022, 2024, 2025}, 2024))

    def test_the_nearest_year_before_or_after(self):
        self.assertEqual(2025, benchmarks.nearest_year({2021, 2025}, 2024))
        self.assertEqual(2023, benchmarks.nearest_year({2023, 2027}, 2024))

    def test_a_tie_takes_the_earlier_year(self):
        self.assertEqual(2023, benchmarks.nearest_year({2023, 2025}, 2024))

    def test_more_than_5_years_away_is_not_used(self):
        self.assertIsNone(benchmarks.nearest_year({2018, 2030}, 2024))
        # The other direction: 5 years away is used.
        self.assertEqual(2019, benchmarks.nearest_year({2019, 2030}, 2024))

    def test_the_year_note(self):
        self.assertEqual("WDI 2021, 3 years before the survey",
                         benchmarks.year_note("WDI", 2021, 2024))
        self.assertEqual("WDI 2025, 1 year after the survey",
                         benchmarks.year_note("WDI", 2025, 2024))
        self.assertIsNone(benchmarks.year_note("WDI", 2024, "2024"))
        self.assertIsNone(benchmarks.year_note("WDI", None, 2024))


class TheFetchTests(unittest.TestCase):
    """fetch_wdi and the ILOSTAT pickers with the date range."""

    def test_one_request_with_the_date_range(self):
        opener = Opener({"worldbank": wdi_body([("SP.POP.TOTL", 2023, 9.0)])})
        found = benchmarks.fetch_wdi("TST", 2024, ["SP.POP.TOTL"], opener)
        self.assertEqual(1, len(opener.urls))
        self.assertIn("date=2019:2029", opener.urls[0])
        self.assertIn("per_page=1000", opener.urls[0])
        self.assertEqual({"SP.POP.TOTL": 9.0}, found["values"])
        self.assertEqual({"SP.POP.TOTL": 2023}, found["years"])

    def test_the_survey_year_wins_over_a_nearer_null(self):
        opener = Opener({"worldbank": wdi_body([
            ("SP.POP.TOTL", 2024, 5.0), ("SP.POP.TOTL", 2023, 4.0),
            ("SL.UEM.TOTL.ZS", 2024, None), ("SL.UEM.TOTL.ZS", 2025, 7.5),
            ("SL.UEM.TOTL.ZS", 2022, 6.5)])})
        found = benchmarks.fetch_wdi("TST", 2024, ["SP.POP.TOTL", "SL.UEM.TOTL.ZS"],
                                     opener)
        self.assertEqual(5.0, found["values"]["SP.POP.TOTL"])
        self.assertEqual(2024, found["years"]["SP.POP.TOTL"])
        # A null of the survey year is no value: the nearest year wins.
        self.assertEqual(7.5, found["values"]["SL.UEM.TOTL.ZS"])
        self.assertEqual(2025, found["years"]["SL.UEM.TOTL.ZS"])

    def test_a_group_takes_one_common_year(self):
        opener = Opener({"worldbank": wdi_body([
            ("SP.POP.1564.TO", 2024, 10.0), ("SP.POP.1564.TO", 2022, 9.0),
            ("SP.POP.65UP.TO", 2022, 2.0)])})
        found = benchmarks.fetch_wdi(
            "TST", 2024, list(benchmarks.POPULATION_15_INDICATORS), opener,
            together=(benchmarks.POPULATION_15_INDICATORS,))
        self.assertEqual({"SP.POP.1564.TO": 9.0, "SP.POP.65UP.TO": 2.0},
                         found["values"])
        self.assertEqual({2022}, set(found["years"].values()))
        # The other direction: without the group, each series takes its own
        # nearest year.
        alone = benchmarks.fetch_wdi(
            "TST", 2024, list(benchmarks.POPULATION_15_INDICATORS), opener)
        self.assertEqual(2024, alone["years"]["SP.POP.1564.TO"])

    def test_a_refusal_of_the_api_raises(self):
        refused = json.dumps([{"message": [{"id": "120", "key": "Invalid value",
                                            "value": "The provided parameter value "
                                                     "is not valid"}]}])
        with self.assertRaisesRegex(ValueError, "refused the request"):
            benchmarks.fetch_wdi("TST", 2024, ["NOT.AN.ID"],
                                 Opener({"worldbank": refused}))

    def test_the_ilostat_rate_and_counts_take_the_nearest_year(self):
        opener = Opener({"rplumber": ilostat_body([(2022, 3.2), (2027, 4.1)])})
        found = benchmarks.fetch_ilostat("UNE_DEAP_SEX_AGE_RT_A", "TST", 2024,
                                         opener, sex="SEX_T")
        self.assertIn("timefrom=2019&timeto=2029", opener.urls[0])
        # 2022 is 2 years away and 2027 is 3 years away.
        self.assertEqual((3.2, 2022), benchmarks.rate_pick(found["rows"], 2024))
        self.assertEqual((4.1, 2027), benchmarks.rate_pick(found["rows"], 2026))
        self.assertEqual((None, None), benchmarks.rate_pick(found["rows"], 2010))
        rows = [{"classif1.label": "Sector: Total", "obs_value": "200", "time": "2022"},
                {"classif1.label": "Sector: Agriculture", "obs_value": "50",
                 "time": "2022"},
                {"classif1.label": "Sector: Total", "obs_value": "100", "time": "2024"}]
        # 2024 has no Agriculture count, so 2022 gives the share.
        self.assertEqual((25.0, 2022), benchmarks.counts_pick(rows, 2024, "Agriculture"))


class TheCacheYearsTests(unittest.TestCase):
    """build_cache records the year of each value and keeps the lookups."""

    def opener(self, population_year=2023):
        # CHANGED (2026-10-03, ilopop): the two ILOSTAT population series
        # answer with no row, so a WDI population more than 5 years away
        # gives no population from ILOSTAT either. Before, the fake answered
        # every ILOSTAT URL with the rate rows, and no test asked these
        # series. Owner, 2026-10-03: "Yes. take it from ILOSTAT".
        return Opener({
            "worldbank": wdi_body([
                ("SP.POP.TOTL", population_year, 3_000_000.0),
                ("SP.POP.1564.TO", 2024, 2_000_000.0),
                ("SP.POP.65UP.TO", 2024, 400_000.0),
                ("SL.UEM.TOTL.ZS", 2024, 11.0)]),
            "POP_2WAP_SEX_AGE_NB_A": ilostat_body([]),
            "CLD_2POP_SEX_AGE_NB_A": ilostat_body([]),
            "rplumber": ilostat_body([(2022, 7.0)])})

    def build(self, root: Path, opener):
        with contextlib.redirect_stdout(io.StringIO()):
            return benchmarks.build_cache(
                root, country="TST", year=2024,
                rows=["unemployment_rate"], opener=opener, consented=True)

    def test_the_years_and_the_population_helpers(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.build(Path(tmp), self.opener())
            cache = benchmarks.read_cache(result["path"])
            self.assertEqual(2023, cache["sources"]["wdi"]["years"]["SP.POP.TOTL"])
            self.assertEqual(2022, cache["sources"]["ilostat"]["years"]
                             ["unemployment_rate"])
            self.assertEqual(7.0, cache["sources"]["ilostat"]["values"]
                             ["unemployment_rate"])
            self.assertTrue(benchmarks.holds_population(cache))
            self.assertEqual(2023, benchmarks.population_year(cache))
            self.assertEqual(2024, benchmarks.population_15_year(cache))

    def test_a_cache_from_before_gives_the_survey_year(self):
        cache = {"year": 2024, "sources": {"wdi": {"values": {"SP.POP.TOTL": 5.0}}}}
        self.assertEqual(2024, benchmarks.population_year(cache))
        self.assertTrue(benchmarks.holds_population(cache))
        # The other direction: no population, or a population of 0, is no
        # population.
        self.assertFalse(benchmarks.holds_population({"sources": {}}))
        self.assertFalse(benchmarks.holds_population(
            {"sources": {"wdi": {"values": {"SP.POP.TOTL": 0}}}}))
        self.assertFalse(benchmarks.holds_population(None))

    def test_a_population_more_than_5_years_away_is_no_population(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.build(Path(tmp), self.opener(population_year=2017))
            cache = benchmarks.read_cache(result["path"])
            self.assertFalse(benchmarks.holds_population(cache))
            self.assertIsNone(benchmarks.population_year(cache))

    def test_a_re_fetch_keeps_the_saved_lookups(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.build(Path(tmp), self.opener())
            path = Path(result["path"])
            benchmarks.lookup(path, country="TST", survey_year=2024,
                              indicator="SL.UEM.TOTL.ZS", opener=self.opener())
            self.build(Path(tmp), self.opener())
            self.assertIsNotNone(benchmarks.saved_lookup(path, "SL.UEM.TOTL.ZS", 2024))


class TheLookupTests(unittest.TestCase):
    """benchmarks.lookup with a fake opener (the brief's test list of item 7
    for one series: exact year, nearest after, nearest before, nothing, and
    the cache)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "Work" / "harmonization" / "benchmarks.json"

    def look(self, rows, indicator="SP.POP.TOTL", **options):
        opener = Opener({"worldbank": wdi_body(rows)})
        answer, fetched = benchmarks.lookup(self.path, country="TST", survey_year=2024,
                                            indicator=indicator, opener=opener, **options)
        return answer, fetched, opener

    def test_the_exact_year(self):
        answer, fetched, opener = self.look([("SP.POP.TOTL", 2024, 7.0),
                                             ("SP.POP.TOTL", 2023, 6.0)])
        self.assertTrue(fetched)
        self.assertEqual(("found", 7.0, 2024), (answer["status"], answer["value"],
                                                answer["year"]))
        self.assertEqual("total population", answer["label"])

    def test_the_nearest_year_after(self):
        answer, _fetched, _opener = self.look([("SP.POP.TOTL", 2026, 8.0),
                                               ("SP.POP.TOTL", 2020, 6.0)])
        self.assertEqual((8.0, 2026), (answer["value"], answer["year"]))

    def test_the_nearest_year_before(self):
        answer, _fetched, _opener = self.look([("SP.POP.TOTL", 2021, 6.0),
                                               ("SP.POP.TOTL", 2028, 9.0)])
        self.assertEqual((6.0, 2021), (answer["value"], answer["year"]))

    def test_an_asked_year(self):
        answer, _fetched, opener = self.look([("SP.POP.TOTL", 2015, 5.0)], year=2015)
        self.assertIn("date=2010:2020", opener.urls[0])
        self.assertEqual((2015, 2015, 2024), (answer["year"], answer["asked_year"],
                                              answer["survey_year"]))

    def test_nothing_is_saved_as_none_and_the_repeat_makes_no_web_call(self):
        answer, fetched, _opener = self.look([("SP.POP.TOTL", 2010, 5.0)])
        self.assertTrue(fetched)
        self.assertEqual(("none", None, None), (answer["status"], answer["value"],
                                                answer["year"]))

        def no_web(url):
            raise AssertionError(f"a cached lookup made a web call: {url}")

        again, fetched = benchmarks.lookup(self.path, country="TST", survey_year=2024,
                                           indicator="SP.POP.TOTL", opener=no_web)
        self.assertFalse(fetched)
        self.assertEqual(answer, again)
        # The lookup kept the other parts of a cache that did not exist.
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual("TST", saved["country"])
        self.assertIn("SP.POP.TOTL|2024", saved["lookups"])

    def test_a_found_value_repeats_from_the_cache(self):
        self.look([("SP.POP.TOTL", 2024, 7.0)])

        def no_web(url):
            raise AssertionError(f"a cached lookup made a web call: {url}")

        again, fetched = benchmarks.lookup(self.path, country="TST", survey_year=2024,
                                           indicator="sp.pop.totl", opener=no_web)
        self.assertFalse(fetched)
        self.assertEqual(7.0, again["value"])

    def test_an_ilostat_series_of_the_row_table(self):
        opener = Opener({"rplumber": ilostat_body([(2023, 4.4)])})
        answer, _fetched = benchmarks.lookup(
            self.path, country="TST", survey_year=2024,
            indicator="ILOSTAT:unemployment_rate", opener=opener)
        self.assertIn("id=UNE_DEAP_SEX_AGE_RT_A", opener.urls[0])
        self.assertIn("&sex=SEX_T&classif1=AGE_YTHADULT_YGE15", opener.urls[0])
        self.assertEqual(("ILOSTAT", 4.4, 2023), (answer["source"], answer["value"],
                                                  answer["year"]))

    def test_an_id_of_no_known_form_is_refused_with_no_web_call(self):
        for indicator in ("", "pop; DROP", "ILOSTAT:no_such_row",
                          "ILOSTAT:employment_rate", "SP POP TOTL", "x" * 70):
            with self.subTest(indicator=indicator):
                with self.assertRaises(benchmarks.UnknownIndicator):
                    benchmarks.lookup(self.path, country="TST", survey_year=2024,
                                      indicator=indicator,
                                      opener=lambda url: self.fail(url))
        self.assertFalse(self.path.exists())

    def test_an_id_that_the_api_does_not_know_is_saved_once(self):
        refused = json.dumps([{"message": [{"id": "120", "key": "Invalid value",
                                            "value": "not valid"}]}])
        opener = Opener({"worldbank": refused})
        with self.assertRaises(benchmarks.UnknownIndicator):
            benchmarks.lookup(self.path, country="TST", survey_year=2024,
                              indicator="NOT.AN.ID", opener=opener)
        with self.assertRaises(benchmarks.UnknownIndicator):
            benchmarks.lookup(self.path, country="TST", survey_year=2024,
                              indicator="NOT.AN.ID", opener=opener)
        self.assertEqual(1, len(opener.urls))

    def test_a_failed_call_is_not_saved(self):
        opener = Opener({"worldbank": OSError("the network is off")})
        with self.assertRaises(OSError):
            benchmarks.lookup(self.path, country="TST", survey_year=2024,
                              indicator="SP.POP.TOTL", opener=opener)
        self.assertIsNone(benchmarks.saved_lookup(self.path, "SP.POP.TOTL", 2024))
        # The other direction: the next lookup tries again and is saved.
        self.look([("SP.POP.TOTL", 2024, 7.0)])
        self.assertIsNotNone(benchmarks.saved_lookup(self.path, "SP.POP.TOTL", 2024))

    def test_a_broken_cache_is_never_overwritten(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{ broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.look([("SP.POP.TOTL", 2024, 7.0)])
        self.assertEqual("{ broken", self.path.read_text(encoding="utf-8"))


# Added (2026-10-03, benchmarks finish, items 1 and 2). An answer of
# rplumber.ilo.org that is not the expected CSV, for example the HTML page of
# a captive portal, parsed as an empty CSV. The lookup then saved it as
# "none", so a later run with a working network never asked again. Such an
# answer is now a failed call: it is not saved, and the fetch counts a failed
# request. The owner's go-ahead for these fixes: "we need to give the agent a
# WDI agent tool" and "I want this all done over night". Every answer below
# is invented.
HTML_PAGE = ("<!DOCTYPE html>\n<html><head><title>Sign in to the network</title>"
             "</head>\n<body><p>Sign in to use this network.</p></body></html>\n")
NOT_THE_CSV = {"an HTML page": HTML_PAGE,
               "a plain-text error": "Service Unavailable\n",
               "an empty answer": "",
               "a CSV of other columns": '"code","name"\n"X1","Y1"\n'}


def no_web(url):
    raise AssertionError(f"a cached lookup made a web call: {url}")


class TheAnswerThatIsNotTheCsvTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "Work" / "harmonization" / "benchmarks.json"

    def lookup(self, opener, indicator="ILOSTAT:unemployment_rate"):
        return benchmarks.lookup(self.path, country="TST", survey_year=2024,
                                 indicator=indicator, opener=opener)

    def test_fetch_ilostat_refuses_an_answer_that_is_not_the_csv(self):
        for what, body in NOT_THE_CSV.items():
            with self.subTest(answer=what):
                with self.assertRaises(ValueError) as caught:
                    benchmarks.fetch_ilostat("UNE_DEAP_SEX_AGE_RT_A", "TST", 2024,
                                             Opener({"rplumber": body}), sex="SEX_T")
                # A refusal names an unknown id; this is a failed call.
                self.assertNotIn("refused the request", str(caught.exception))
        # The other direction: a header with no row is a real empty answer.
        found = benchmarks.fetch_ilostat("UNE_DEAP_SEX_AGE_RT_A", "TST", 2024,
                                         Opener({"rplumber": ilostat_body([])}),
                                         sex="SEX_T")
        self.assertEqual([], found["rows"])

    def test_a_lookup_of_an_answer_that_is_not_the_csv_is_not_saved(self):
        for what, body in NOT_THE_CSV.items():
            with self.subTest(answer=what):
                with self.assertRaises(ValueError) as caught:
                    self.lookup(Opener({"rplumber": body}))
                self.assertNotIsInstance(caught.exception, benchmarks.UnknownIndicator)
                self.assertIsNone(benchmarks.saved_lookup(
                    self.path, "ILOSTAT:unemployment_rate", 2024))
        # A later run with a working network asks again and saves the value.
        opener = Opener({"rplumber": ilostat_body([(2024, 6.5)])})
        answer, fetched = self.lookup(opener)
        self.assertTrue(fetched)
        self.assertEqual(1, len(opener.urls))
        self.assertEqual(("found", 6.5, 2024), (answer["status"], answer["value"],
                                                answer["year"]))
        self.assertIsNotNone(benchmarks.saved_lookup(
            self.path, "ILOSTAT:unemployment_rate", 2024))

    def test_a_real_empty_answer_is_still_saved_as_none(self):
        answer, fetched = self.lookup(Opener({"rplumber": ilostat_body([])}))
        self.assertTrue(fetched)
        self.assertEqual(("none", None, None), (answer["status"], answer["value"],
                                                answer["year"]))
        again, fetched = self.lookup(no_web)
        self.assertFalse(fetched)
        self.assertEqual(answer, again)

    def test_a_wdi_html_answer_still_raises_and_is_not_saved(self):
        with self.assertRaises(ValueError) as caught:
            self.lookup(Opener({"worldbank": HTML_PAGE}), indicator="SP.POP.TOTL")
        self.assertNotIsInstance(caught.exception, benchmarks.UnknownIndicator)
        self.assertIsNone(benchmarks.saved_lookup(self.path, "SP.POP.TOTL", 2024))

    def build(self, opener):
        with contextlib.redirect_stdout(io.StringIO()):
            return benchmarks.build_cache(Path(self._tmp.name), country="TST",
                                          year=2024, opener=opener, consented=True)

    def test_a_fetch_of_answers_that_are_not_the_data_fails_every_request(self):
        result = self.build(Opener({"worldbank": HTML_PAGE, "rplumber": HTML_PAGE}))
        self.assertEqual("written", result["status"])
        # CHANGED (2026-10-03, ilopop): the WDI request gives no population, so
        # the fetch also asks ILOSTAT for the population aged 15+ and the
        # children aged 0 to 14. The counts were 7 requests, 7 failed and 6
        # sentences of an answer that is not the CSV; they are 9, 9 and 8. In
        # the other direction they were (7, 0); they are (9, 0). Owner,
        # 2026-10-03, on the offer "When the WDI data service fails, as it did
        # today, the run would take the population from ILOSTAT instead":
        # "Yes. take it from ILOSTAT".
        # CHANGED (2026-10-04, code compare): the full fetch also sends the 4
        # ILOSTAT requests of the stored series, and each gets the page too.
        # The counts were 9, 9 and 8; they are 13, 13 and 12. In the other
        # direction they were (9, 0); they are (13, 0). Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): the empstat series of
        # ILOSTAT gets a request of its own (5 requests of the stored series,
        # not 4), and it gets the page too. The counts were 13, 13 and 12;
        # they are 14, 14 and 13. In the other direction they were (13, 0);
        # they are (14, 0). Owner, 2026-10-08: "why ILOStat estimates only
        # showing paid employee, how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): 2 more requests, and each gets the page too. The counts were 14, 14 and 13; they are 16, 16 and 15. The lstatus series of
        # ILOSTAT are four count series with a request each, in place of two
        # rate series with a request each, so the stored series send 7
        # requests, not 5. Owner, 2026-10-25: "So can we pull the counts
        # instead of the percent".
        # CHANGED (2026-11-14, industry counts): 1 more request, the
        # industry series of ILOSTAT in code form, and it gets the page too.
        # The counts were 16, 16 and 15. They are 17, 17 and 16.
        self.assertEqual(17, result["requests"])
        self.assertEqual(17, result["failed_requests"])
        self.assertEqual(16, sum("not the expected CSV" in sentence
                                 for sentence in result["sentences"]))
        self.assertIsNone(result["population_note"])
        # The other direction: real answers with no value fail no request.
        result = self.build(Opener({"worldbank": wdi_body([]),
                                    "rplumber": ilostat_body([])}))
        # CHANGED (2026-10-25, benchmark counts): 2 more requests of the stored
        # series (the lstatus counts). It was (14, 0).
        # CHANGED (2026-11-14, industry counts): 1 more request of the
        # stored series (the industry series). It was (16, 0).
        self.assertEqual((17, 0), (result["requests"], result["failed_requests"]))
        self.assertEqual({"wdi": (0, 9), "ilostat": (0, 11)}, result["counts"])


if __name__ == "__main__":
    unittest.main()
