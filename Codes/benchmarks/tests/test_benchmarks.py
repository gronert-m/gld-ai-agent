"""Tests for the benchmark fetch: the parsers, the cache and the CLI.

Every web answer is a fixture with the real response shape. The whole
module runs under a refusing socket, which proves that no test touches
the network. Every number is invented, except the fixture values
copied from the real API shapes.

CHANGED (2026-09-25, harmonization-2): benchmarks.py moved to
Codes/benchmarks, and the card parts were removed. The tests of the
band flags, the allow-list gate of the card block, the golden card
block, ours_numbers, the page declarations and the report extraction
left this file with that code.
"""
from __future__ import annotations

import contextlib
import io
import json
import socket
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import benchmarks  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    """A socket constructor that refuses every call."""

    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a benchmark test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def scripted_ask(answers):
    held = list(answers)

    def ask(prompt):
        if not held:
            raise EOFError
        return held.pop(0)

    return ask


# ---------------------------------------------------------------------------
# the fixtures, in the real response shapes
# ---------------------------------------------------------------------------

WDI_BODY = [
    {"page": 1, "pages": 1, "per_page": 60, "total": 4},
    [
        {"indicator": {"id": "SL.UEM.TOTL.ZS"}, "date": "2024",
         "value": 11.557},
        {"indicator": {"id": "SL.AGR.EMPL.ZS"}, "date": "2024",
         "value": 34.7666736005864},
        {"indicator": {"id": "SL.IND.EMPL.ZS"}, "date": "2024",
         "value": 56.908},
        {"indicator": {"id": "SL.SRV.EMPL.ZS"}, "date": "2024",
         "value": None},
    ],
]

ILOSTAT_HEADER = ('"ref_area.label","source.label","indicator.label",'
                  '"sex.label","classif1.label","time","obs_value",'
                  '"obs_status.label","note_classif.label",'
                  '"note_indicator.label","note_source.label"')

RATE_CSV = "﻿" + ILOSTAT_HEADER + "\n" + (
    '"Georgia","LFS - Labour Force Survey",'
    '"Unemployment rate by sex and age (%)","Total",'
    '"Age (Youth, adults): 15+","2024",7.467,,,,'
    '"Repository: ILO-STATISTICS - Micro data processing"\n')


def _counts_line(category: str, value: float) -> str:
    return ('"Georgia","LFS - Labour Force Survey",'
            '"Employment by sex and economic activity (thousands)",'
            f'"Total","Economic activity (Broad sector): {category}",'
            f'"2024",{value},,,,'
            '"Repository: ILO-STATISTICS - Micro data processing"\n')


COUNTS_CSV = "﻿" + ILOSTAT_HEADER + "\n" + "".join([
    _counts_line("Total", 1821.308),
    _counts_line("Agriculture", 595.106),
    _counts_line("Industry", 304.635),
    _counts_line("Services", 872.776),
    _counts_line("Not classified", 48.79),
])


class FakeOpener:
    """Answers the two APIs from fixtures and records every URL."""

    def __init__(self):
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        if "api.worldbank.org" in url:
            return json.dumps(WDI_BODY)
        if "UNE_DEAP_SEX_AGE_RT_A" in url:
            return RATE_CSV
        if "EMP_TEMP_SEX_ECO_NB_A" in url:
            return COUNTS_CSV
        # CHANGED (2026-10-03, ilopop): the two ILOSTAT population series of
        # a fetch with no WDI population answer with no row, as a real answer
        # with no value. Before, no test asked them. Owner, 2026-10-03: "Yes.
        # take it from ILOSTAT".
        if any(series in url for series, _code in
               benchmarks.ILOSTAT_POPULATION_SERIES):
            return "\ufeff" + ILOSTAT_HEADER + "\n"
        raise AssertionError(f"unexpected URL: {url}")


CACHE_ROWS = ["unemployment_rate", "share_agriculture",
              "share_industry", "share_services"]


def build_cache(root: Path, answers=("yes",), opener=None):
    opener = opener if opener is not None else FakeOpener()
    with contextlib.redirect_stdout(io.StringIO()):
        result = benchmarks.build_cache(
            root, country="GEO", year=2024, rows=CACHE_ROWS,
            opener=opener, ask=scripted_ask(list(answers)))
    return result, opener


# A saved cache. Every number is invented.
def mock_cache() -> dict:
    return {
        "survey": "GEO_2024_LFS", "country": "GEO", "year": 2024,
        "fetched_utc": "2026-09-23T00:00:00Z",
        "band": 1.5, "band_note": benchmarks.BAND_NOTE,
        "sources": {
            "wdi": {"url": "recorded", "values": {
                "SL.EMP.TOTL.SP.ZS": 56.908,
                "SL.UEM.TOTL.ZS": 11.557,
                "SL.AGR.EMPL.ZS": 34.7666736005864}},
            "ilostat": {"urls": [], "values": {
                "unemployment_rate": 7.467,
                "share_agriculture": 32.7},
                "notes": {"share_agriculture": benchmarks.COUNTS_NOTE}},
            "report": {"file": "report.pdf", "values": {
                "employment_rate": 47.1, "unemployment_rate": 13.9},
                "receipts": {}}}}


# ---------------------------------------------------------------------------
# the fetch parsers
# ---------------------------------------------------------------------------


class TestFetchers(unittest.TestCase):
    def test_wdi_parse_from_the_real_shape(self):
        opener = FakeOpener()
        found = benchmarks.fetch_wdi(
            "GEO", 2024,
            ["SL.UEM.TOTL.ZS", "SL.AGR.EMPL.ZS", "SL.IND.EMPL.ZS",
             "SL.SRV.EMPL.ZS"], opener)
        # CHANGED (2026-10-02, benchmarks): the request asks for the years
        # from 5 before to 5 after the survey year, on a page of 1,000 rows.
        # It was "date=2024&format=json&per_page=60". Owner, 2026-10-02:
        # "the nearest year with a value, before or after the survey year, at
        # most 5 years away (one request with a date range, not one per
        # year)". The values below are of 2024, as before.
        self.assertEqual(found["url"], (
            "https://api.worldbank.org/v2/country/GEO/indicator/"
            "SL.UEM.TOTL.ZS;SL.AGR.EMPL.ZS;SL.IND.EMPL.ZS;"
            "SL.SRV.EMPL.ZS?source=2&date=2019:2029&format=json&per_page=1000"))
        self.assertEqual(found["values"]["SL.UEM.TOTL.ZS"], 11.557)
        self.assertEqual(found["values"]["SL.AGR.EMPL.ZS"],
                         34.7666736005864)
        self.assertIsNone(found["values"]["SL.SRV.EMPL.ZS"],
                          "a null stays an honest hole")

    def test_ilostat_rate_parse_with_the_bom(self):
        opener = FakeOpener()
        found = benchmarks.fetch_ilostat(
            "UNE_DEAP_SEX_AGE_RT_A", "GEO", 2024, opener,
            sex="SEX_T", classif1="AGE_YTHADULT_YGE15")
        self.assertIn("&sex=SEX_T&classif1=AGE_YTHADULT_YGE15",
                      found["url"])
        self.assertEqual(len(found["rows"]), 1)
        self.assertEqual(found["rows"][0]["ref_area.label"], "Georgia",
                         "the BOM does not leak into the first header")
        self.assertEqual(benchmarks._rate_value(found["rows"], 2024),
                         7.467)

    def test_counts_become_shares_to_one_decimal(self):
        opener = FakeOpener()
        found = benchmarks.fetch_ilostat("EMP_TEMP_SEX_ECO_NB_A",
                                         "GEO", 2024, opener,
                                         sex="SEX_T")
        rows = found["rows"]
        self.assertEqual(
            benchmarks._counts_share(rows, 2024, "Agriculture"), 32.7)
        self.assertEqual(
            benchmarks._counts_share(rows, 2024, "Industry"), 16.7)
        self.assertEqual(
            benchmarks._counts_share(rows, 2024, "Services"), 47.9)


# ---------------------------------------------------------------------------
# the cache
# ---------------------------------------------------------------------------


class TestCache(unittest.TestCase):
    def test_a_declined_consent_fetches_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, opener = build_cache(Path(tmp), answers=["no"])
            self.assertEqual(result["status"], "declined")
            self.assertEqual(opener.urls, [])
            self.assertFalse(benchmarks.cache_path(tmp).exists())

    def test_the_consent_names_what_leaves_the_machine(self):
        lines = " ".join(benchmarks.fetch_consent_lines("GEO", 2024))
        self.assertIn("the country code GEO", lines)
        self.assertIn("the year 2024", lines)
        self.assertIn("api.worldbank.org", lines)
        self.assertIn("rplumber.ilo.org", lines)
        self.assertIn("No survey data leaves this machine", lines)

    def test_the_cache_holds_the_values_and_the_counts_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _ = build_cache(Path(tmp))
            self.assertEqual(result["status"], "written")
            saved = json.loads(Path(result["path"])
                               .read_text(encoding="utf-8"))
            self.assertEqual(saved["band"], 1.5)
            self.assertEqual(saved["band_note"], benchmarks.BAND_NOTE)
            wdi = saved["sources"]["wdi"]["values"]
            self.assertEqual(wdi["SL.UEM.TOTL.ZS"], 11.557)
            self.assertIsNone(wdi["SL.SRV.EMPL.ZS"])
            ilostat = saved["sources"]["ilostat"]
            self.assertEqual(ilostat["values"]["unemployment_rate"],
                             7.467)
            self.assertEqual(ilostat["values"]["share_agriculture"],
                             32.7)
            self.assertEqual(ilostat["values"]["share_industry"], 16.7)
            self.assertEqual(ilostat["values"]["share_services"], 47.9)
            self.assertEqual(ilostat["notes"]["share_agriculture"],
                             benchmarks.COUNTS_NOTE)
            self.assertNotIn("unemployment_rate", ilostat["notes"],
                             "a published rate carries no counts note")

    def test_a_hand_edited_value_shows_after_a_reread(self):
        # CHANGED (2026-09-25, harmonization-2): the test read the value
        # through the card block (attach_benchmark and render_card),
        # which the branch removed. It now reads it through read_cache.
        with tempfile.TemporaryDirectory() as tmp:
            result, _ = build_cache(Path(tmp))
            path = Path(result["path"])
            saved = json.loads(path.read_text(encoding="utf-8"))
            saved["sources"]["ilostat"]["values"]["share_agriculture"] \
                = 30.0
            path.write_text(json.dumps(saved), encoding="utf-8")
            cache = benchmarks.read_cache(path)
            self.assertEqual(30.0, cache["sources"]["ilostat"]["values"]
                             ["share_agriculture"])

    def test_read_cache_never_needs_the_network_and_tolerates_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "benchmarks.json"
            held = mock_cache()
            held["band"] = "2.0"
            held["sources"]["wdi"]["values"]["SL.UEM.TOTL.ZS"] = "11.6"
            held["sources"]["wdi"]["values"]["SL.AGR.EMPL.ZS"] = "junk"
            path.write_text(json.dumps(held), encoding="utf-8")
            cache = benchmarks.read_cache(path)
            self.assertEqual(cache["band"], 2.0)
            wdi = cache["sources"]["wdi"]["values"]
            self.assertEqual(wdi["SL.UEM.TOTL.ZS"], 11.6)
            self.assertIsNone(wdi["SL.AGR.EMPL.ZS"],
                              "an unreadable edit becomes a hole")

    def test_a_rebuild_keeps_the_paid_report_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _ = build_cache(Path(tmp))
            path = Path(result["path"])
            saved = json.loads(path.read_text(encoding="utf-8"))
            saved["sources"]["report"] = {
                "file": "report.pdf", "values": {"employment_rate": 47.1},
                "receipts": {"employment_rate": {
                    "page": 3, "quote": "invented", "sure": True}}}
            path.write_text(json.dumps(saved), encoding="utf-8")
            result, _ = build_cache(Path(tmp))
            again = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(again["sources"]["report"]["values"]
                             ["employment_rate"], 47.1)


class TestThePopulation(unittest.TestCase):
    """The WDI total population of the weight card (build B2, spec S5).

    Added (2026-10-01, B2 new constructions). The owner approved the B2 spec
    on 2026-09-30: "Yes approve". Spec S5: "The benchmark step
    (Codes/benchmarks/benchmarks.py) also fetches the WDI total population
    (SP.POP.TOTL) into benchmarks.json. Tests use a fixture, with no network
    call." The population below is invented."""

    POPULATION = 3_700_000.0

    def opener(self, population=True):
        rows = list(WDI_BODY[1])
        if population:
            rows.append({"indicator": {"id": "SP.POP.TOTL"}, "date": "2024",
                         "value": self.POPULATION})
        body = json.dumps([WDI_BODY[0], rows])
        fake = FakeOpener()

        def answer(url):
            if "api.worldbank.org" in url:
                fake.urls.append(url)
                return body
            return fake(url)

        answer.urls = fake.urls
        return answer

    def test_the_population_is_saved_from_the_one_wdi_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            opener = self.opener()
            result, _ = build_cache(Path(tmp), opener=opener)
            self.assertEqual("written", result["status"])
            wdi_urls = [url for url in opener.urls if "worldbank" in url]
            self.assertEqual(1, len(wdi_urls))
            self.assertIn("SP.POP.TOTL", wdi_urls[0])
            cache = benchmarks.read_cache(result["path"])
            self.assertEqual(self.POPULATION, benchmarks.population(cache))
            # The rate counts stay over the 4 rates of the rows: the
            # population is not a rate.
            self.assertEqual((3, 4), result["counts"]["wdi"])
            # CHANGED (2026-10-03, ilopop): the WDI answer of this test holds
            # the total population but not the two series of the population
            # aged 15 and over, so the fetch asks ILOSTAT for that population
            # in one more request. The count was 3. Owner, 2026-10-03, on the
            # offer "When the WDI data service fails, as it did today, the run
            # would take the population from ILOSTAT instead": "Yes. take it
            # from ILOSTAT".
            self.assertEqual(4, result["requests"])
            self.assertEqual(["POP_2WAP_SEX_AGE_NB_A"],
                             [series for url in opener.urls
                              for series, _code in benchmarks.ILOSTAT_POPULATION_SERIES
                              if series in url])

    def test_a_missing_population_stays_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _ = build_cache(Path(tmp), opener=self.opener(population=False))
            cache = benchmarks.read_cache(result["path"])
            self.assertIsNone(benchmarks.population(cache))
        # A cache from before the population, and no cache, give None too.
        self.assertIsNone(benchmarks.population(mock_cache()))
        self.assertIsNone(benchmarks.population(None))


class TestThePopulationAged15AndOver(unittest.TestCase):
    """The WDI population aged 15 and over of the weight rule (build B4b).

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "The benchmark step
    also fetches the population aged 15 and over." It is the sum of the WDI
    populations aged 15 to 64 and aged 65 and above, in the one WDI request
    (decision B4b-D12). The populations below are invented."""

    ADULTS = 2_000_000.0
    OLD = 500_000.0

    def opener(self, values):
        rows = list(WDI_BODY[1])
        rows += [{"indicator": {"id": ind}, "date": "2024", "value": value}
                 for ind, value in values.items()]
        body = json.dumps([WDI_BODY[0], rows])
        fake = FakeOpener()

        def answer(url):
            if "api.worldbank.org" in url:
                fake.urls.append(url)
                return body
            return fake(url)

        answer.urls = fake.urls
        return answer

    def test_the_two_series_are_in_the_one_wdi_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            opener = self.opener({"SP.POP.1564.TO": self.ADULTS,
                                  "SP.POP.65UP.TO": self.OLD})
            result, _ = build_cache(Path(tmp), opener=opener)
            wdi_urls = [url for url in opener.urls if "worldbank" in url]
            self.assertEqual(1, len(wdi_urls))
            for ind in ("SP.POP.TOTL", "SP.POP.1564.TO", "SP.POP.65UP.TO"):
                self.assertIn(ind, wdi_urls[0])
            cache = benchmarks.read_cache(result["path"])
            self.assertEqual(self.ADULTS + self.OLD,
                             benchmarks.population_15_plus(cache))
            # The rate counts stay over the 4 rates of the rows.
            self.assertEqual((3, 4), result["counts"]["wdi"])
            # CHANGED (2026-10-03, ilopop): the WDI answer of this test holds
            # no total population, so the fetch asks ILOSTAT for the
            # population aged 15+ and the children aged 0 to 14 in two more
            # requests. The count was 3. The population aged 15 and over stays
            # the WDI sum above. Owner, 2026-10-03, on the offer "When the WDI
            # data service fails, as it did today, the run would take the
            # population from ILOSTAT instead": "Yes. take it from ILOSTAT".
            self.assertEqual(5, result["requests"])

    def test_one_missing_series_gives_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _ = build_cache(Path(tmp), opener=self.opener(
                {"SP.POP.1564.TO": self.ADULTS}))
            cache = benchmarks.read_cache(result["path"])
            self.assertIsNone(benchmarks.population_15_plus(cache))
        # A cache from before B4b, and no cache, give None too.
        self.assertIsNone(benchmarks.population_15_plus(mock_cache()))
        self.assertIsNone(benchmarks.population_15_plus(None))
        # A value of 0 is no population.
        zero = mock_cache()
        zero["sources"]["wdi"]["values"].update(
            {"SP.POP.1564.TO": 0.0, "SP.POP.65UP.TO": self.OLD})
        self.assertIsNone(benchmarks.population_15_plus(zero))


class TestTheDefaultOpener(unittest.TestCase):
    """The live opener must name itself with a User-Agent header.

    rplumber.ilo.org answers HTTP 403 to the Python default agent,
    measured on 2026-09-24, so a header-less opener fetches nothing.
    """

    def test_the_request_carries_the_user_agent(self):
        seen = {}

        class FakeAnswer:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b"body"

        def fake_urlopen(request, timeout=None):
            seen["agent"] = request.headers.get("User-agent")
            seen["url"] = request.full_url
            return FakeAnswer()

        import urllib.request
        with mock.patch.object(urllib.request, "urlopen", fake_urlopen):
            body = benchmarks._default_opener("https://example.org/x")
        self.assertEqual("body", body)
        self.assertEqual(benchmarks.USER_AGENT, seen["agent"])
        self.assertEqual("https://example.org/x", seen["url"])


class TestCachePathConvention(unittest.TestCase):
    """The cache must land in the durable Work folder of the survey."""

    def test_the_gld_folder_work_is_the_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "TST_2026_LFS"
            (survey / "TST_2026_LFS_V01_M" / "Data").mkdir(parents=True)
            gld = survey / "TST_2026_LFS_V01_M_V01_A_GLD"
            (gld / "Work").mkdir(parents=True)
            path = benchmarks.cache_path(survey)
            wanted = (gld / "Work" / "harmonization"
                      / "benchmarks.json").resolve()
            self.assertEqual(wanted, Path(path).resolve())


class TestNumberedCategoryLabels(unittest.TestCase):
    """ILOSTAT numbers the ICSE-93 categories; the number is noise.

    The labels below are the live feed's own, measured 2026-09-24.
    """

    def test_a_numbered_label_matches_its_category(self):
        rows = [
            {"classif1.label": "Status in employment (ICSE-93): Total",
             "obs_value": "1821.308", "time": "2024"},
            {"classif1.label": "Status in employment (ICSE-93): "
                               "2. Employers",
             "obs_value": "44.258", "time": "2024"},
            {"classif1.label": "Status in employment (ICSE-93): "
                               "3. Own-account workers",
             "obs_value": "312.583", "time": "2024"},
            {"classif1.label": "Status in employment (ICSE-93): "
                               "5. Contributing family workers",
             "obs_value": "84.633", "time": "2024"},
        ]
        self.assertEqual(2.4, benchmarks._counts_share(
            rows, 2024, "Employers"))
        self.assertEqual(17.2, benchmarks._counts_share(
            rows, 2024, "Own-account workers"))
        self.assertEqual(4.6, benchmarks._counts_share(
            rows, 2024, "Contributing family workers"))


class TestTheFetchCli(unittest.TestCase):
    """The fetch CLI reads the survey context or the folder name and
    honors the consent."""

    def _survey(self, tmp, with_context=True):
        survey = Path(tmp) / "TST_2026_LFS"
        harm = (survey / "TST_2026_LFS_V01_M_V01_A_GLD" / "Work"
                / "harmonization")
        harm.mkdir(parents=True)
        (survey / "TST_2026_LFS_V01_M" / "Data").mkdir(parents=True)
        if with_context:
            (harm / "survey_context.json").write_text(json.dumps(
                {"survey": "TST_2026_LFS", "country": "GEO",
                 "year": "2024"}), encoding="utf-8")
        return survey

    def test_a_missing_context_uses_the_folder_name(self):
        # CHANGED (2026-09-25, harmonization-2): survey_context.py was
        # removed, so a missing context no longer refuses. The folder
        # name CCC_YYYY_SURV gives the country and the year.
        with tempfile.TemporaryDirectory() as tmp:
            survey = self._survey(tmp, with_context=False)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = benchmarks.main([str(survey)],
                                       ask=lambda prompt: "no")
            self.assertEqual(code, 0)
            # CHANGED (2026-10-01, B2 new constructions): the question names
            # the population (spec S5). It was "Fetch the benchmark rates
            # for TST 2026?".
            self.assertIn("Fetch the benchmark rates and the population for "
                          "TST 2026?", out.getvalue())
            self.assertFalse(benchmarks.cache_path(survey).is_file())

    def test_a_folder_name_that_does_not_split_refuses_politely(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "not a survey"
            survey.mkdir()
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = benchmarks.main([str(survey), "--yes"],
                                       opener=lambda url: self.fail(url))
            self.assertEqual(code, 1)
            self.assertIn("does not split into CCC_YYYY_SURV",
                          out.getvalue())
            self.assertIn("nothing was fetched", out.getvalue())

    def test_a_declined_consent_fetches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = self._survey(tmp)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = benchmarks.main([str(survey)],
                                       ask=lambda prompt: "no")
            self.assertEqual(code, 0)
            # CHANGED (2026-09-25): the words of the mock (section 18).
            self.assertIn("You said no. The step fetched nothing.",
                          out.getvalue())
            # CHANGED (2026-10-01, B2 new constructions): the question
            # names the population (spec S5). It was "Fetch the benchmark
            # rates for GEO 2024?".
            self.assertIn("Fetch the benchmark rates and the population for "
                          "GEO 2024?", out.getvalue())
            self.assertFalse(benchmarks.cache_path(survey).is_file())

    def test_yes_fetches_through_the_opener_into_the_cache(self):
        wdi = json.dumps([{"page": 1}, [
            {"indicator": {"id": "SL.UEM.TOTL.ZS"}, "date": "2024",
             "value": 11.557}]])
        csv_head = ('"ref_area.label","source.label","indicator.label",'
                    '"sex.label","classif1.label","time","obs_value",'
                    '"obs_status.label","note_classif.label",'
                    '"note_indicator.label","note_source.label"\n')

        def opener(url):
            return wdi if "worldbank" in url else csv_head
        with tempfile.TemporaryDirectory() as tmp:
            survey = self._survey(tmp)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = benchmarks.main([str(survey), "--yes"],
                                       opener=opener)
            self.assertEqual(code, 0)
            text = out.getvalue()
            # CHANGED (2026-09-25): the result line of the mock (section
            # 6) counts the rates of each source. The fake WDI answer
            # holds 1 of the 9 rates, and the fake ILOSTAT answers hold
            # no row.
            self.assertIn("benchmark rates: WDI 1 of 9, ILOSTAT 0 of 11",
                          text)
            path = benchmarks.cache_path(survey)
            self.assertTrue(path.is_file())
            cache = benchmarks.read_cache(path)
            self.assertEqual(
                11.557,
                cache["sources"]["wdi"]["values"]["SL.UEM.TOTL.ZS"])
