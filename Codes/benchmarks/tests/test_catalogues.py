"""Tests of the catalogues, the search and the wider lookup.

Added (2026-10-03, compare). Owner, 2026-10-03: "Yes, we need that, not just
for ILOSTAT, but also for WDI and the official report. so i can ask it, can
you compare our estimates with the official report or ILOSTAT? If not
vailable taht year, it uses the nearest year by default but flags it". The
brief: search_ilostat and search_wdi download each catalogue once and cache
it, so "a search makes no web call after that". The download asks no
question, because addition A of the brief removed the lookup consent. The
lookup also takes "any ILOSTAT series id with filters (sex, classif1 such as
an age band, classif2 such as an education level, as the catalogue names
them)".

The catalogue rows copy the header, the ids and the titles of the real
catalogues (measured on 2026-10-03). Every data value, year and source in
the answers is invented, in the real response shape. The whole module runs
under a refusing socket, so no test touches the network. (C) marks a test
that a check stops a fault, (W) a test that correct work gets through.
"""
from __future__ import annotations

import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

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


# The header of the real ILOSTAT catalogue (2026-10-03) and a few of its rows.
TOC_HEADER = ('"id","indicator","indicator.label","freq","freq.label","rep_var",'
              '"rep_var.label","classification","classif.labels","data.start",'
              '"data.end","last.update","n.records","n.records.all","n.ref_area",'
              '"with.region","subject","subject.label","database","database.label"')
TOC_ROWS = [
    ("UNE_DEAP_SEX_AGE_RT_A", "Unemployment rate by sex and age (%)", "A",
     "sex, age", 1947, 2027),
    ("UNE_DEAP_SEX_EDU_RT_A", "Unemployment rate by sex and education (%)", "A",
     "sex, education", 1970, 2025),
    ("POP_XWAP_SEX_AGE_EDU_NB_A",
     "Working-age population by sex, age and education (thousands)", "A",
     "sex, age, education", 1970, 2025),
    ("POP_XWAP_SEX_AGE_EDU_NB_Q",
     "Working-age population by sex, age and education (thousands)", "Q",
     "sex, age, education", 1987, 2026),
    ("EAP_DWAP_SEX_AGE_RT_A", "Labour force participation rate by sex and age (%)",
     "A", "sex, age", 1946, 2027),
    ("SDG_0111_SEX_AGE_RT_A",
     "SDG indicator 1.1.1: Working poverty rate by sex and age (%)", "A",
     "sex, age", 2000, 2025),
]


def toc_body(rows=TOC_ROWS) -> str:
    lines = [f'"{sid}","{sid[:-2]}","{title}","{freq}","x","r","r","c","{labels}",'
             f'{start},{end},"02/10/2026 07:04:13",1,1,197,,"POP","s","EMI","d"'
             for sid, title, freq, labels, start, end in rows]
    return "﻿" + TOC_HEADER + "\n" + "\n".join(lines) + "\n"


def wdi_list(rows) -> str:
    """The WDI list: [meta, rows]. Each row is (id, name, topics)."""
    return json.dumps([
        {"page": 1, "pages": 1, "per_page": "20000", "total": len(rows)},
        [{"id": sid, "name": name, "unit": "", "source": {"id": "2", "value": "WDI"},
          "topics": [{"id": "4", "value": topic + " "} for topic in topics]}
         for sid, name, topics in rows]])


WDI_ROWS = [
    ("SE.SEC.CUAT.UP.ZS", "Educational attainment, at least completed upper "
     "secondary, population 25+, total (%) (cumulative)", ["Education", "Gender"]),
    ("SE.PRM.CUAT.ZS", "Educational attainment, at least completed primary, "
     "population 25+ years, total (%) (cumulative)", ["Education"]),
    ("SL.UEM.TOTL.ZS", "Unemployment, total (% of total labor force) (modeled ILO "
     "estimate)", ["Social Protection & Labor"]),
    # An id of another form: the lookup refuses it, so the catalogue leaves it out.
    ("per_si_allsi.cov_pop_tot", "Coverage of social insurance programs (% of "
     "population)", ["Social Protection & Labor"]),
]

# The header of a real ILOSTAT data answer in the form "both" (2026-10-03).
BOTH_HEADER = ('"ref_area","ref_area.label","source","source.label","indicator",'
               '"indicator.label","sex","sex.label","classif1","classif1.label",'
               '"classif2","classif2.label","time","obs_value","obs_status",'
               '"obs_status.label","note_classif","note_classif.label",'
               '"note_indicator","note_indicator.label","note_source",'
               '"note_source.label"')
EDU_LABEL = "Working-age population by sex, age and education (thousands)"
EDU_LABELS = {"EDU_ISCED11_TOTAL": "Education (ISCED-11): Total",
              "EDU_ISCED11_2": "Education (ISCED-11): 2. Lower secondary education",
              "EDU_ISCED11_3": "Education (ISCED-11): 3. Upper secondary education",
              "EDU_ISCED11_6": "Education (ISCED-11): 6. Bachelor's or equivalent level"}
AGE_LABELS = {"AGE_YTHADULT_YGE15": "Age (Youth, adults): 15+",
              "AGE_YTHADULT_YGE25": "Age (Youth, adults): 25+"}
SEX_LABELS = {"SEX_T": "Total", "SEX_M": "Male", "SEX_F": "Female"}


def both_rows(year_values, *, source="BA:1", source_label="LFS - Labour Force Survey"):
    """Invented rows: (sex, classif1, classif2, year, value)."""
    return [(source, source_label, sex, age, edu, year, value)
            for sex, age, edu, year, value in year_values]


def both_body(rows, *, label=EDU_LABEL, indicator="POP_XWAP_SEX_AGE_EDU_NB") -> str:
    lines = []
    for source, source_label, sex, age, edu, year, value in rows:
        lines.append(
            f'"TST","Invented","{source}","{source_label}","{indicator}","{label}",'
            f'"{sex}","{SEX_LABELS[sex]}","{age}","{AGE_LABELS[age]}",'
            f'"{edu}","{EDU_LABELS[edu]}","{year}",{value},,,,,,,,')
    return "﻿" + BOTH_HEADER + "\n" + "\n".join(lines) + "\n"


class Opener:
    """The fake web: the catalogues and one ILOSTAT series that it filters
    as the API does (the codes of sex, classif1 and classif2)."""

    def __init__(self, rows=(), *, toc=None, wdi=None):
        self.rows = list(rows)
        self.toc = toc_body() if toc is None else toc
        self.wdi = wdi_list(WDI_ROWS) if wdi is None else wdi
        self.urls: list[str] = []

    def __call__(self, url):
        self.urls.append(url)
        if url == benchmarks.ILOSTAT_TOC_URL:
            if isinstance(self.toc, Exception):
                raise self.toc
            return self.toc
        if url == benchmarks.WDI_LIST_URL:
            return self.wdi
        if "rplumber.ilo.org/data/indicator/" in url:
            query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
            kept = [row for row in self.rows
                    if all(query.get(name) in (None, row[index]) for name, index
                           in (("sex", 2), ("classif1", 3), ("classif2", 4)))]
            return both_body(kept)
        raise AssertionError(f"unexpected URL: {url}")


def no_web(url):
    raise AssertionError(f"a web call was made: {url}")


class TheCatalogueTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "Work" / "harmonization" / benchmarks.CATALOGUE_NAME

    def test_a_search_finds_the_education_series(self):
        # (W) The words of the owner's education series find it first.
        opener = Opener()
        series, fetched = benchmarks.load_catalogue(self.path, "ilostat", opener)
        self.assertTrue(fetched)
        self.assertEqual([benchmarks.ILOSTAT_TOC_URL], opener.urls)
        hits = benchmarks.search_catalogue(series, "working-age population education")
        self.assertEqual("POP_XWAP_SEX_AGE_EDU_NB_A", hits[0]["id"])
        self.assertEqual({"id": "POP_XWAP_SEX_AGE_EDU_NB_A",
                          "title": EDU_LABEL, "years": "1970-2025",
                          "breakdowns": "sex, age, education"}, hits[0])
        # Only annual series: the quarterly copy of the series is left out.
        self.assertNotIn("POP_XWAP_SEX_AGE_EDU_NB_Q", [item["id"] for item in series])
        # The best score comes first: both words of "unemployment rate".
        hits = benchmarks.search_catalogue(series, "unemployment rate education")
        self.assertEqual(["UNE_DEAP_SEX_EDU_RT_A", "UNE_DEAP_SEX_AGE_RT_A"],
                         [item["id"] for item in hits[:2]])
        # (C) Words that match nothing give no hit, and stop words alone give none.
        self.assertEqual([], benchmarks.search_catalogue(series, "zebra crossings"))
        self.assertEqual([], benchmarks.search_catalogue(series, "the and of"))

    def test_a_search_gives_at_most_10_series(self):
        # Added (2026-10-03, compare fix): the verifier made the search give
        # every hit, and no test failed. The brief: a search "returns up to
        # 10 ids". 12 invented annual series hold the word "unemployment",
        # and the last one also holds "youth", so it scores best.
        rows = [(f"UNE_TEST{index:02d}_SEX_AGE_RT_A",
                 f"Unemployment rate, invented series {index} (%)", "A", "sex, age",
                 2000, 2025) for index in range(11)]
        rows.append(("UNE_YOUTH_SEX_AGE_RT_A", "Youth unemployment rate (%)", "A",
                     "sex, age", 2000, 2025))
        series, _fetched = benchmarks.load_catalogue(self.path, "ilostat",
                                                     Opener(toc=toc_body(rows)))
        self.assertEqual(12, len(series))
        # (C) 12 series match, and the search gives 10, the best first.
        hits = benchmarks.search_catalogue(series, "youth unemployment")
        self.assertEqual(10, len(hits))
        self.assertEqual("UNE_YOUTH_SEX_AGE_RT_A", hits[0]["id"])
        # (W) A search with fewer hits gives each of them.
        self.assertEqual(["UNE_YOUTH_SEX_AGE_RT_A"],
                         [item["id"] for item in benchmarks.search_catalogue(series,
                                                                             "youth")])

    def test_the_catalogue_is_downloaded_once(self):
        # (W) The second load reads the file; no web call.
        benchmarks.load_catalogue(self.path, "ilostat", Opener())
        series, fetched = benchmarks.load_catalogue(self.path, "ilostat", no_web)
        self.assertFalse(fetched)
        self.assertEqual(5, len(series))
        # The WDI list goes into the same file, and the ILOSTAT part stays.
        wdi, fetched = benchmarks.load_catalogue(self.path, "wdi", Opener())
        self.assertTrue(fetched)
        held = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual({"ilostat", "wdi"}, set(held))
        self.assertEqual(benchmarks.WDI_LIST_URL, held["wdi"]["url"])
        # The WDI search; an id of another form is left out of the list.
        self.assertNotIn("per_si_allsi.cov_pop_tot", [item["id"] for item in wdi])
        hits = benchmarks.search_catalogue(wdi, "educational attainment upper secondary")
        self.assertEqual({"id": "SE.SEC.CUAT.UP.ZS", "title": WDI_ROWS[0][1],
                          "topics": "Education, Gender"}, hits[0])
        self.assertEqual(wdi, benchmarks.load_catalogue(self.path, "wdi", no_web)[0])

    def test_a_failed_download_keeps_nothing(self):
        # (C) A failed GET and an answer that is not the catalogue keep nothing.
        with self.assertRaises(OSError):
            benchmarks.load_catalogue(self.path, "ilostat",
                                      Opener(toc=OSError("no route to host")))
        self.assertFalse(self.path.exists())
        with self.assertRaises(ValueError):
            benchmarks.load_catalogue(self.path, "ilostat",
                                      Opener(toc="<html><body>Sign in</body></html>"))
        self.assertFalse(self.path.exists())
        # (W) The next call tries again and keeps the catalogue.
        series, fetched = benchmarks.load_catalogue(self.path, "ilostat", Opener())
        self.assertTrue(fetched)
        self.assertTrue(self.path.is_file())

    def test_the_catalogue_get_sends_no_survey_data(self):
        # The two catalogue URLs hold no country code and no year.
        for url in (benchmarks.ILOSTAT_TOC_URL, benchmarks.WDI_LIST_URL):
            with self.subTest(url=url):
                self.assertNotIn("country", url)
                self.assertNotIn("ref_area", url)
                self.assertNotIn("date=", url)


class TheWiderLookupTests(unittest.TestCase):
    ROWS = both_rows([
        ("SEX_T", "AGE_YTHADULT_YGE25", "EDU_ISCED11_TOTAL", 2023, 900.0),
        ("SEX_T", "AGE_YTHADULT_YGE25", "EDU_ISCED11_3", 2023, 300.0),
        ("SEX_T", "AGE_YTHADULT_YGE25", "EDU_ISCED11_6", 2023, 90.0),
        ("SEX_M", "AGE_YTHADULT_YGE25", "EDU_ISCED11_3", 2023, 160.0),
        ("SEX_T", "AGE_YTHADULT_YGE15", "EDU_ISCED11_3", 2023, 410.0),
        ("SEX_T", "AGE_YTHADULT_YGE25", "EDU_ISCED11_3", 2019, 280.0),
    ])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.cache = Path(self._tmp.name) / "benchmarks.json"

    def look(self, opener, filters, *, year=None):
        return benchmarks.lookup(self.cache, country="TST", survey_year=2024,
                                 indicator="POP_XWAP_SEX_AGE_EDU_NB_A", year=year,
                                 opener=opener, filters=filters)

    def test_a_lookup_with_filters_picks_the_right_row(self):
        # (W) Three filters leave one row: its value.
        opener = Opener(self.ROWS)
        answer, fetched = self.look(opener, {"sex": "SEX_T",
                                             "classif1": "AGE_YTHADULT_YGE25",
                                             "classif2": "EDU_ISCED11_3"})
        self.assertTrue(fetched)
        self.assertEqual(("found", 300.0, 2023), (answer["status"], answer["value"],
                                                  answer["year"]))
        self.assertEqual("thousands", answer["unit"])
        self.assertEqual("LFS - Labour Force Survey", answer["data_source"])
        self.assertEqual({"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE25",
                          "classif2": "EDU_ISCED11_3"}, answer["fixed"])
        url = opener.urls[0]
        self.assertIn("id=POP_XWAP_SEX_AGE_EDU_NB_A&ref_area=TST&timefrom=2019&timeto=2029"
                      "&type=both&format=.csv", url)
        self.assertTrue(url.endswith("&classif1=AGE_YTHADULT_YGE25"
                                     "&classif2=EDU_ISCED11_3&sex=SEX_T"), url)
        # (W) Two filters leave the breakdown of the education levels.
        answer, _fetched = self.look(Opener(self.ROWS), {"sex": "SEX_T",
                                                         "classif1": "AGE_YTHADULT_YGE25"})
        self.assertIsNone(answer["value"])
        self.assertEqual(["classif2"], answer["breakdown"])
        self.assertEqual([("EDU_ISCED11_TOTAL", 900.0), ("EDU_ISCED11_3", 300.0),
                          ("EDU_ISCED11_6", 90.0)],
                         [(row["codes"]["classif2"], row["value"])
                          for row in answer["rows"]])
        self.assertEqual("Education (ISCED-11): 3. Upper secondary education",
                         answer["rows"][1]["label"])

    def test_the_nearest_year_is_used_and_named(self):
        # (W) The survey year 2024 has no value: 2023 is the nearest.
        answer, _fetched = self.look(Opener(self.ROWS), {
            "sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE25", "classif2": "EDU_ISCED11_3"})
        self.assertEqual((2023, 2024, 2024), (answer["year"], answer["asked_year"],
                                              answer["survey_year"]))
        self.assertEqual("ILOSTAT 2023, 1 year before the survey",
                         benchmarks.year_note("ILOSTAT", answer["year"], 2024))
        # (C) A value of the survey year has no year note.
        rows = self.ROWS + both_rows([("SEX_T", "AGE_YTHADULT_YGE25", "EDU_ISCED11_3",
                                       2024, 310.0)])
        answer, _fetched = benchmarks.lookup(
            Path(self._tmp.name) / "other.json", country="TST", survey_year=2024,
            indicator="POP_XWAP_SEX_AGE_EDU_NB_A", opener=Opener(rows),
            filters={"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE25",
                     "classif2": "EDU_ISCED11_3"})
        self.assertEqual((2024, 310.0), (answer["year"], answer["value"]))
        self.assertIsNone(benchmarks.year_note("ILOSTAT", answer["year"], 2024))

    def test_one_source_of_a_year_is_used_and_the_others_named(self):
        rows = both_rows([("SEX_T", "AGE_YTHADULT_YGE25", "EDU_ISCED11_3", 2023, 300.0)]) \
            + both_rows([("SEX_T", "AGE_YTHADULT_YGE25", "EDU_ISCED11_3", 2023, 999.0)],
                        source="PC:9", source_label="PC - Population Census")
        answer, _fetched = self.look(Opener(rows), {"sex": "SEX_T",
                                                    "classif1": "AGE_YTHADULT_YGE25"})
        self.assertEqual(300.0, answer["value"])
        self.assertEqual("LFS - Labour Force Survey", answer["data_source"])
        self.assertEqual(["PC - Population Census"], answer["other_sources"])

    def test_the_cache_answers_a_repeat_and_keys_the_filters(self):
        filters = {"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE25"}
        first, fetched = self.look(Opener(self.ROWS), filters)
        self.assertTrue(fetched)
        # (W) The same filters in another order: the cache, no web call.
        again, fetched = self.look(no_web, {"classif1": "AGE_YTHADULT_YGE25",
                                            "sex": "SEX_T"})
        self.assertFalse(fetched)
        self.assertEqual(first, again)
        held = json.loads(self.cache.read_text(encoding="utf-8"))["lookups"]
        self.assertIn("POP_XWAP_SEX_AGE_EDU_NB_A|classif1=AGE_YTHADULT_YGE25;sex=SEX_T|2024",
                      held)
        # (C) Other filters are another lookup: a web call.
        opener = Opener(self.ROWS)
        _answer, fetched = self.look(opener, {"sex": "SEX_M",
                                              "classif1": "AGE_YTHADULT_YGE25"})
        self.assertTrue(fetched)
        self.assertEqual(1, len(opener.urls))

    def test_a_filter_of_another_form_is_refused_before_any_call(self):
        # (C) The filter goes into a URL, so only a code passes.
        for filters in ({"sex": "SEX_T&ref_area=XYZ"}, {"sex": "total sex"},
                        {"age": "AGE_YTHADULT_YGE25"}, ["SEX_T"]):
            with self.subTest(filters=filters):
                with self.assertRaises(benchmarks.BadFilter):
                    self.look(no_web, filters)
        # (C) A filter on a WDI id or on a row of the fixed table is refused.
        for indicator in ("SL.UEM.TOTL.ZS", "ILOSTAT:unemployment_rate"):
            with self.subTest(indicator=indicator):
                with self.assertRaises(benchmarks.BadFilter):
                    benchmarks.lookup(self.cache, country="TST", survey_year=2024,
                                      indicator=indicator, opener=no_web,
                                      filters={"sex": "SEX_T"})
        # (W) A lowercase code is folded, and a blank filter is left out.
        self.assertEqual({"sex": "SEX_T"},
                         benchmarks.check_filters({"sex": " sex_t ", "classif2": ""}))

    def test_the_ids_of_the_wider_lookup(self):
        self.assertEqual({"source": "ILOSTAT", "id": "POP_XWAP_SEX_AGE_EDU_NB_A",
                          "series": None, "label": "POP_XWAP_SEX_AGE_EDU_NB_A"},
                         benchmarks.lookup_series("ILOSTAT:pop_xwap_sex_age_edu_nb_a"))
        self.assertEqual("ILOSTAT", benchmarks.lookup_series(
            "UNE_DEAP_SEX_AGE_RT_A")["source"])
        # The fixed rows and the WDI ids keep their form.
        self.assertEqual("unemployment_rate", benchmarks.lookup_series(
            "ILOSTAT:unemployment_rate")["row"])
        self.assertEqual("WDI", benchmarks.lookup_series("SE.SEC.CUAT.UP.ZS")["source"])
        # (C) A quarterly series, a WDI id behind the ILOSTAT prefix and a
        # text are no id.
        for text in ("POP_XWAP_SEX_AGE_EDU_NB_Q", "ILOSTAT:SL.UEM.TOTL.ZS",
                     "ILOSTAT:no_such_row", "drop table", "UNE_DEAP_SEX_AGE_RT_A;x"):
            with self.subTest(text=text):
                self.assertIsNone(benchmarks.lookup_series(text))

    def test_no_row_is_none_and_is_kept(self):
        answer, _fetched = self.look(Opener([]), {"sex": "SEX_T"})
        self.assertEqual(("none", None, None, []),
                         (answer["status"], answer["value"], answer["year"],
                          answer["rows"]))
        again, fetched = self.look(no_web, {"sex": "SEX_T"})
        self.assertFalse(fetched)
        self.assertEqual("none", again["status"])


if __name__ == "__main__":
    unittest.main()
