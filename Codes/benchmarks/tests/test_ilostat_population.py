"""The population from ILOSTAT when WDI gives none (benchmarks.build_cache).

Added (2026-10-03, ilopop). Owner, 2026-10-03, on the offer "When the WDI
data service fails, as it did today, the run would take the population from
ILOSTAT instead": "Yes. take it from ILOSTAT". On 2026-10-03 the WDI data API
answered 502 to every data request for hours, while ILOSTAT answered.

Every web answer comes from a fake opener with the real response shape, and
the module refuses a network socket, so no test touches the network. The
THA 2003 values are the live values of 2026-10-03 (rplumber.ilo.org,
POP_2WAP_SEX_AGE_NB_A at AGE_YTHADULT_YGE15 and CLD_2POP_SEX_AGE_NB_A at
AGE_CLDVERSION_Y00-14, sex total). Every other number is invented. (C) marks
a test that a check stops a fault, (W) a test that correct work gets
through.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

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


ADULTS = benchmarks.POPULATION_15_SERIES[0]
CHILDREN = benchmarks.POPULATION_0_14_SERIES[0]
POPULATION_IDS = (ADULTS, CHILDREN)
ILO = benchmarks.ILOSTAT_POPULATION
WDI_DOWN = OSError("HTTP Error 502: Bad Gateway")


def wdi_body(rows) -> str:
    """A WDI answer: [meta, rows]. Each row is (id, year, value)."""
    return json.dumps([
        {"page": 1, "pages": 1, "per_page": 1000, "total": len(rows)},
        [{"indicator": {"id": ind}, "date": str(year), "value": value}
         for ind, year, value in rows]])


# The header of an ILOSTAT answer with type=label and a classif1 filter,
# measured on 2026-10-03.
HEADER = ('"ref_area.label","source.label","indicator.label","sex.label",'
          '"classif1.label","time","obs_value"')


def ilostat_body(series: str, rows) -> str:
    """An ILOSTAT answer with a BOM: one row per (year, value in thousands)."""
    label = {ADULTS: "Age (Youth, adults): 15+", CHILDREN: "Age: '0-14"}.get(series, "Total")
    lines = [f'"Invented","ILO - Modelled Estimates","{series}","Total","{label}",'
             f'"{year}",{value}' for year, value in rows]
    return "﻿" + HEADER + "\n" + "\n".join(lines) + "\n"


class Opener:
    """The fake web. ``wdi`` maps a WDI id to its (year, value) rows, or the
    whole WDI request to an Exception. ``ilostat`` maps an ILOSTAT id to its
    (year, value) rows or to an Exception. Every URL is recorded."""

    def __init__(self, *, wdi=None, ilostat=None):
        self.wdi = wdi if isinstance(wdi, Exception) else dict(wdi or {})
        self.ilostat = dict(ilostat or {})
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        if "api.worldbank.org" in url:
            if isinstance(self.wdi, Exception):
                raise self.wdi
            asked = url.split("/indicator/", 1)[1].split("?", 1)[0].split(";")
            return wdi_body([(ind, year, value) for ind in asked
                             for year, value in self.wdi.get(ind, [])])
        if "rplumber.ilo.org/data/indicator/" in url:
            series = parse_qs(urlsplit(url).query)["id"][0]
            found = self.ilostat.get(series, [])
            if isinstance(found, Exception):
                raise found
            return ilostat_body(series, found)
        raise AssertionError(f"unexpected URL: {url}")

    def population_urls(self) -> list[str]:
        return [url for url in self.urls if any(f"id={series}&" in url
                                                for series in POPULATION_IDS)]


# The live values of THA 2003, measured on 2026-10-03 (thousands).
THA_ADULTS = 49974.435
THA_CHILDREN = 14893.733
WDI_POPULATIONS = {"SP.POP.TOTL": [(2024, 3_700_000.0)],
                   "SP.POP.1564.TO": [(2024, 2_000_000.0)],
                   "SP.POP.65UP.TO": [(2024, 500_000.0)],
                   "SL.UEM.TOTL.ZS": [(2024, 9.5)]}


def fetch(root: Path, opener, *, year=2024, country="TST", heard=None):
    with contextlib.redirect_stdout(io.StringIO()):
        return benchmarks.build_cache(root, country=country, year=year,
                                      opener=opener, consented=True,
                                      on_request=heard)


class TheFetchTests(unittest.TestCase):
    """The six cases of the brief, item 5."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def cache(self, result):
        return benchmarks.read_cache(result["path"])

    def test_wdi_answers_and_ilostat_gets_no_population_request(self):
        # (W) WDI gives both populations: no ILOSTAT population request, and
        # the block records WDI with the year.
        opener = Opener(wdi=WDI_POPULATIONS, ilostat={ADULTS: [(2024, 1.0)],
                                                     CHILDREN: [(2024, 1.0)]})
        result = fetch(self.root, opener)
        self.assertEqual([], opener.population_urls())
        # CHANGED (2026-10-04, code compare): 4 more requests, those of the
        # stored series (shortlist.own_requests). It was 7. Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): one more request, the
        # empstat series of ILOSTAT in the counts form. It was 11. Owner,
        # 2026-10-08: "how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): 2 more requests. It was 12. The lstatus series of
        # ILOSTAT are four count series with a request each, in place of two
        # rate series with a request each, so the stored series send 7
        # requests, not 5. Owner, 2026-10-25: "So can we pull the counts
        # instead of the percent".
        # CHANGED (2026-11-14, industry counts): 1 more request, the
        # industry series of ILOSTAT in code form. It was 14.
        self.assertEqual(15, result["requests"])
        self.assertIsNone(result["population_note"])
        cache = self.cache(result)
        self.assertEqual(3_700_000.0, benchmarks.population(cache))
        self.assertEqual(2_500_000.0, benchmarks.population_15_plus(cache))
        for kind in (benchmarks.TOTAL, benchmarks.AGED_15_PLUS):
            self.assertEqual("WDI", benchmarks.population_source(cache, kind))
            self.assertEqual("WDI", cache["population"][kind]["source"])
            self.assertEqual(2024, cache["population"][kind]["year"])

    def test_wdi_fails_and_ilostat_gives_both(self):
        # (W) The WDI request fails (HTTP 502, as on 2026-10-03). ILOSTAT
        # gives the population aged 15+ and the children of THA 2003.
        opener = Opener(wdi=WDI_DOWN, ilostat={ADULTS: [(2003, THA_ADULTS)],
                                               CHILDREN: [(2003, THA_CHILDREN)]})
        result = fetch(self.root, opener, year=2003, country="THA")
        urls = opener.population_urls()
        self.assertEqual(2, len(urls))
        self.assertIn("id=POP_2WAP_SEX_AGE_NB_A&ref_area=THA&timefrom=1998&timeto=2008",
                      urls[0])
        self.assertIn("&sex=SEX_T&classif1=AGE_YTHADULT_YGE15", urls[0])
        self.assertIn("&sex=SEX_T&classif1=AGE_CLDVERSION_Y00-14", urls[1])
        cache = self.cache(result)
        self.assertEqual(64_868_168.0, benchmarks.population(cache))
        self.assertEqual(49_974_435.0, benchmarks.population_15_plus(cache))
        self.assertTrue(benchmarks.holds_population(cache))
        self.assertEqual(2003, benchmarks.population_year(cache))
        self.assertEqual(2003, benchmarks.population_15_year(cache))
        for kind in (benchmarks.TOTAL, benchmarks.AGED_15_PLUS):
            self.assertEqual(ILO, benchmarks.population_source(cache, kind))
            self.assertEqual(ILO, cache["population"][kind]["source"])
        self.assertEqual([ADULTS, CHILDREN], cache["population"]["total"]["series"])
        self.assertEqual([ADULTS], cache["population"]["aged_15_plus"]["series"])
        self.assertEqual(urls, cache["population"]["urls"])
        # WDI stays a hole: the WDI values hold no population.
        self.assertIsNone(cache["sources"]["wdi"]["values"]["SP.POP.TOTL"])
        self.assertEqual("WDI did not answer; the population comes from ILOSTAT "
                         "(UN estimates).", result["population_note"])
        # The failed WDI request counts, so the next run asks again.
        # CHANGED (2026-10-04, code compare): 4 more requests, those of the
        # stored series. It was 9. Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): one more request, the
        # empstat series of ILOSTAT in the counts form. It was 13. Owner,
        # 2026-10-08: "how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): 2 more requests. It was 14. The lstatus series of
        # ILOSTAT are four count series with a request each, in place of two
        # rate series with a request each, so the stored series send 7
        # requests, not 5. Owner, 2026-10-25: "So can we pull the counts
        # instead of the percent".
        # CHANGED (2026-11-14, industry counts): 1 more request, the
        # industry series of ILOSTAT in code form. It was 16.
        self.assertEqual(17, result["requests"])
        self.assertEqual(1, result["failed_requests"])
        self.assertEqual(1, benchmarks.failed_requests(cache))

    def test_wdi_gives_the_total_but_not_the_15_plus_pair(self):
        # (W) Only the population aged 15+ comes from ILOSTAT, in one request.
        opener = Opener(wdi={"SP.POP.TOTL": [(2024, 3_700_000.0)],
                             "SP.POP.1564.TO": [(2024, 2_000_000.0)]},
                        ilostat={ADULTS: [(2024, 2600.0)], CHILDREN: [(2024, 9.0)]})
        result = fetch(self.root, opener)
        self.assertEqual(1, len(opener.population_urls()))
        self.assertIn(f"id={ADULTS}&", opener.population_urls()[0])
        cache = self.cache(result)
        self.assertEqual(3_700_000.0, benchmarks.population(cache))
        self.assertEqual("WDI", benchmarks.population_source(cache))
        self.assertEqual(2_600_000.0, benchmarks.population_15_plus(cache))
        self.assertEqual(ILO, benchmarks.population_source(cache, benchmarks.AGED_15_PLUS))
        self.assertEqual("WDI has no population aged 15+ within 5 years of 2024; the "
                         "population aged 15+ comes from ILOSTAT (UN estimates).",
                         result["population_note"])
        # CHANGED (2026-10-04, code compare): 4 more requests, those of the
        # stored series. It was (8, 0). Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): one more request, the
        # empstat series of ILOSTAT in the counts form. It was (12, 0). Owner,
        # 2026-10-08: "how about self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): 2 more requests. It was (13, 0). The lstatus series of
        # ILOSTAT are four count series with a request each, in place of two
        # rate series with a request each, so the stored series send 7
        # requests, not 5. Owner, 2026-10-25: "So can we pull the counts
        # instead of the percent".
        # CHANGED (2026-11-14, industry counts): 1 more request, the
        # industry series of ILOSTAT in code form. It was (15, 0).
        self.assertEqual((16, 0), (result["requests"], result["failed_requests"]))

    def test_wdi_with_no_value_in_the_window_gives_both_from_ilostat(self):
        # (W) WDI answers, but its populations are more than 5 years away.
        opener = Opener(wdi={"SP.POP.TOTL": [(2015, 3_700_000.0)],
                             "SL.UEM.TOTL.ZS": [(2024, 9.5)]},
                        ilostat={ADULTS: [(2024, 2600.0)], CHILDREN: [(2024, 1100.0)]})
        result = fetch(self.root, opener)
        cache = self.cache(result)
        self.assertEqual(3_700_000.0, benchmarks.population(cache))
        self.assertEqual(ILO, benchmarks.population_source(cache))
        self.assertEqual("WDI has no population within 5 years of 2024; the "
                         "population comes from ILOSTAT (UN estimates).",
                         result["population_note"])
        self.assertEqual(0, result["failed_requests"])

    def test_both_fail_give_no_population(self):
        # (C) WDI and the two ILOSTAT population requests fail: no population,
        # no fallback sentence, and three failed requests.
        opener = Opener(wdi=WDI_DOWN, ilostat={ADULTS: OSError("off"),
                                               CHILDREN: OSError("off")})
        result = fetch(self.root, opener)
        cache = self.cache(result)
        self.assertFalse(benchmarks.holds_population(cache))
        self.assertIsNone(benchmarks.population(cache))
        self.assertIsNone(benchmarks.population_15_plus(cache))
        self.assertIsNone(benchmarks.population_source(cache))
        self.assertIsNone(result["population_note"])
        self.assertEqual(3, result["failed_requests"])
        self.assertEqual({"source": None, "year": None, "value": None, "series": []},
                         cache["population"]["total"])
        self.assertIn(f"the ILOSTAT fetch for {ADULTS} failed: off", result["sentences"])

    def test_a_failed_ilostat_request_gives_no_value(self):
        # (C) The children answer, the population aged 15+ fails: the total
        # needs both, so no population is saved, and the failure counts.
        opener = Opener(wdi=WDI_DOWN, ilostat={ADULTS: OSError("off"),
                                               CHILDREN: [(2024, 1100.0)]})
        result = fetch(self.root, opener)
        cache = self.cache(result)
        self.assertIsNone(benchmarks.population(cache))
        self.assertIsNone(cache["population"]["total"]["value"])
        self.assertEqual(2, benchmarks.failed_requests(cache))
        # (W) The other direction: a real answer with no row is not a failure.
        opener = Opener(wdi=WDI_POPULATIONS)
        opener.wdi.pop("SP.POP.TOTL")
        result = fetch(self.root, opener)
        self.assertEqual(0, benchmarks.failed_requests(self.cache(result)))

    def test_the_thousands_are_multiplied(self):
        # (C) A value in thousands is never a count of persons.
        opener = Opener(wdi=WDI_DOWN, ilostat={ADULTS: [(2024, 1.5)],
                                               CHILDREN: [(2024, 0.25)]})
        cache = self.cache(fetch(self.root, opener))
        self.assertEqual(1500.0, benchmarks.population_15_plus(cache))
        self.assertEqual(1750.0, benchmarks.population(cache))
        self.assertEqual({2003: 49_974_435.0, 2004: 50_691_314.0},
                         benchmarks.persons_by_year([
                             {"time": "2003", "obs_value": "49974.435"},
                             {"time": "2004", "obs_value": "50691.314"},
                             {"time": "2005", "obs_value": ""}]))

    def test_the_nearest_year(self):
        # The population aged 15+ takes the nearest year (a tie takes the
        # earlier year); the total takes the nearest year that both series
        # hold.
        opener = Opener(wdi=WDI_DOWN, ilostat={
            ADULTS: [(2021, 2100.0), (2027, 2700.0)],
            CHILDREN: [(2027, 900.0), (2028, 950.0)]})
        result = fetch(self.root, opener)
        cache = self.cache(result)
        self.assertEqual(2_100_000.0, benchmarks.population_15_plus(cache))
        self.assertEqual(2021, benchmarks.population_15_year(cache))
        self.assertEqual(3_600_000.0, benchmarks.population(cache))
        self.assertEqual(2027, benchmarks.population_year(cache))
        # (C) No common year, or a year more than 5 years away, is no
        # population.
        opener = Opener(wdi=WDI_DOWN, ilostat={ADULTS: [(2024, 2100.0)],
                                               CHILDREN: [(2023, 900.0)]})
        cache = self.cache(fetch(self.root, opener))
        self.assertIsNone(benchmarks.population(cache))
        self.assertEqual(2_100_000.0, benchmarks.population_15_plus(cache))
        opener = Opener(wdi=WDI_DOWN, ilostat={ADULTS: [(2017, 2100.0)],
                                               CHILDREN: [(2017, 900.0)]})
        cache = self.cache(fetch(self.root, opener))
        self.assertIsNone(benchmarks.population(cache))
        self.assertIsNone(benchmarks.population_15_plus(cache))

    def test_the_live_line_names_each_population_request(self):
        heard: list[tuple] = []
        opener = Opener(wdi=WDI_DOWN, ilostat={ADULTS: [(2024, 1.0)],
                                               CHILDREN: [(2024, 1.0)]})
        fetch(self.root, opener, heard=lambda *args: heard.append(args))
        # CHANGED (2026-10-04, code compare): the totals grow by the 4
        # requests of the stored series: 7 is 11 and 9 is 13. The words do not
        # change. Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): the totals grow by one more
        # request, the empstat series of ILOSTAT: 11 is 12 and 13 is 14. The
        # words do not change. Owner, 2026-10-08: "how about self-employed,
        # etc???".
        # CHANGED (2026-10-25, benchmark counts): the totals grow by 2: 12 is 14 and 14 is 16. The words do not change. The lstatus series of
        # ILOSTAT are four count series with a request each, in place of two
        # rate series with a request each, so the stored series send 7
        # requests, not 5. Owner, 2026-10-25: "So can we pull the counts
        # instead of the percent".
        # CHANGED (2026-11-14, industry counts): the totals grow by 1,
        # the industry series of ILOSTAT in code form: 14 is 15 and 16 is 17.
        # The words do not change.
        self.assertEqual([(1, 15, "WDI, 9 rates and the population"),
                          (2, 17, "ILOSTAT population aged 15+ (UN estimates)"),
                          (3, 17, "ILOSTAT population aged 0 to 14 (UN estimates)")],
                         heard[:3])
        self.assertEqual(17, len(heard))


class TheCacheTests(unittest.TestCase):
    """The block ``population`` of a saved cache."""

    def write(self, tmp, body) -> dict:
        path = Path(tmp) / "benchmarks.json"
        path.write_text(json.dumps(body), encoding="utf-8")
        return benchmarks.read_cache(path)

    def block(self, total=None, adults=None, source=ILO, year=2024):
        return {"total": {"source": source, "year": year, "value": total},
                "aged_15_plus": {"source": source, "year": year, "value": adults}}

    def test_a_wdi_value_is_never_replaced(self):
        # (C) A cache with a WDI population and an ILOSTAT block gives WDI.
        with tempfile.TemporaryDirectory() as tmp:
            cache = self.write(tmp, {"year": 2024, "sources": {"wdi": {"values": {
                "SP.POP.TOTL": 5.0, "SP.POP.1564.TO": 2.0, "SP.POP.65UP.TO": 1.0}}},
                "population": self.block(total=9.0, adults=8.0, year=2020)})
            self.assertEqual(5.0, benchmarks.population(cache))
            self.assertEqual(3.0, benchmarks.population_15_plus(cache))
            self.assertEqual("WDI", benchmarks.population_source(cache))
            self.assertEqual(2024, benchmarks.population_year(cache))

    def test_the_block_after_a_hand_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = self.write(tmp, {"year": 2024, "sources": {"wdi": {"values": {
                "SP.POP.TOTL": None}}},
                "population": self.block(total="70.5", adults="junk", year="2023")})
            self.assertEqual(70.5, benchmarks.population(cache))
            self.assertEqual(2023, benchmarks.population_year(cache))
            self.assertTrue(benchmarks.holds_population(cache))
            self.assertIsNone(benchmarks.population_15_plus(cache))
            self.assertIsNone(benchmarks.population_15_year(cache))

    def test_only_an_ilostat_entry_above_0_counts(self):
        # (C) A block entry of WDI is a record, never a value; a value of 0
        # is no population.
        with tempfile.TemporaryDirectory() as tmp:
            for block in (self.block(total=9.0, source="WDI"),
                          self.block(total=0.0), self.block(total=None), {}):
                with self.subTest(block=block):
                    cache = self.write(tmp, {"year": 2024, "sources": {},
                                             "population": block})
                    self.assertFalse(benchmarks.holds_population(cache))
                    self.assertIsNone(benchmarks.population_source(cache))
        # A cache from before the block reads as before.
        self.assertEqual(5.0, benchmarks.population(
            {"sources": {"wdi": {"values": {"SP.POP.TOTL": 5.0}}}}))
        self.assertIsNone(benchmarks.population(None))


class TheCliLineTests(unittest.TestCase):
    """The CLI result line names the fallback in one dim line."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "TST_2024_LFS"
        (self.survey / "TST_2024_LFS_V01_M" / "Data").mkdir(parents=True)
        (self.survey / "TST_2024_LFS_V01_M_V01_A_GLD" / "Work").mkdir(parents=True)

    def run_cli(self, opener) -> list[str]:
        """The lines of one CLI run, without the clock that a plain stream
        puts before each line."""
        with mock.patch.dict(os.environ, {"GLD_PILOT": "1", "GLD_PLAIN": "",
                                          "GLD_THEME": "", "GLD_TRY": "",
                                          "GLD_GLYPHS": ""}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = benchmarks.main([str(self.survey), "--yes"], opener=opener)
        self.assertEqual(0, code)
        return [re.sub(r"^\d\d:\d\d:\d\d ", "", line)
                for line in out.getvalue().split("\n") if line.strip()]

    def test_the_fallback_line(self):
        lines = self.run_cli(Opener(wdi=WDI_DOWN, ilostat={ADULTS: [(2024, 1.0)],
                                                           CHILDREN: [(2024, 1.0)]}))
        self.assertIn("flag  benchmark rates: WDI 0 of 9, ILOSTAT 0 of 11, "
                      "1 web request failed", lines[0])
        self.assertEqual("  WDI did not answer; the population comes from ILOSTAT "
                         "(UN estimates).", lines[1])
        # A WDI answer with no population in the window: the done line, then
        # the fallback line.
        lines = self.run_cli(Opener(wdi={"SL.UEM.TOTL.ZS": [(2024, 9.5)]},
                                    ilostat={ADULTS: [(2024, 1.0)],
                                             CHILDREN: [(2024, 1.0)]}))
        self.assertTrue(lines[0].startswith("ok    benchmark rates: WDI 1 of 9"), lines)
        self.assertEqual(["  WDI has no population within 5 years of 2024; the "
                          "population comes from ILOSTAT (UN estimates)."], lines[1:])

    def test_no_fallback_line_when_wdi_answers_or_both_fail(self):
        lines = self.run_cli(Opener(wdi=WDI_POPULATIONS))
        self.assertEqual(1, len(lines), lines)
        lines = self.run_cli(Opener(wdi=WDI_DOWN, ilostat={ADULTS: OSError("off"),
                                                           CHILDREN: OSError("off")}))
        self.assertNotIn("comes from ILOSTAT", "\n".join(lines))
        self.assertIn("The ILOSTAT fetch for POP_2WAP_SEX_AGE_NB_A failed: off",
                      "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
