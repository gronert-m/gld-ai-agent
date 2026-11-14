"""The stored series of the benchmark fetch (shortlist.py, build_cache).

Added (2026-10-04, code compare). Owner, 2026-10-04: "so it shoudl shortlist
the relevant indicators already in our series rather than looking up the
entire series... and its just code i dont understand why its using
reasoning? its just code you can run", then "yes, do that shortlist, include
occupation". He approved the mockup with "yes".

Every web answer comes from a fake opener with the response shape of the two
APIs (WDI JSON; ILOSTAT CSV, with the code and the label of each column), and
the module refuses a network socket, so no test touches the network. Every
number is invented. (C) marks a test that a check stops a fault, (W) a test
that correct work gets through.
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmarks  # noqa: E402
import shortlist  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a stored series test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


COLUMNS = ("ref_area", "source", "source.label", "indicator", "indicator.label",
           "sex", "sex.label", "classif1", "classif1.label", "classif2",
           "classif2.label", "time", "obs_value")


def row(sex, classif1, year, value, *, label1="", classif2="", label2="",
        source="LFS - Labour Force Survey"):
    """One ILOSTAT row with the codes and the labels of its columns."""
    return {"sex": sex, "classif1": classif1, "classif1.label": label1,
            "classif2": classif2, "classif2.label": label2, "time": str(year),
            "obs_value": str(value), "source.label": source}


class Opener:
    """The fake web. ``wdi`` maps a WDI id to its (year, value) rows, and
    ``ilostat`` maps an ILOSTAT id to its rows (row()) or to an Exception.
    The opener filters the rows by the sex, classif1 and classif2 of the
    URL, as the API does, and records every URL."""

    def __init__(self, *, wdi=None, ilostat=None):
        self.wdi = dict(wdi or {})
        self.ilostat = dict(ilostat or {})
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        if "api.worldbank.org" in url:
            asked = url.split("/indicator/", 1)[1].split("?", 1)[0].split(";")
            return json.dumps([{"page": 1}, [
                {"indicator": {"id": ind}, "date": str(year), "value": value}
                for ind in asked for year, value in self.wdi.get(ind, [])]])
        if "rplumber.ilo.org/data/indicator/" in url:
            query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
            found = self.ilostat.get(query["id"], [])
            if isinstance(found, Exception):
                raise found
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for item in found:
                if all(query.get(name) in (None, item.get(name))
                       for name in ("sex", "classif1", "classif2")):
                    writer.writerow({"ref_area": "TST", "source": "BA:1",
                                     "indicator": query["id"][:-2],
                                     "indicator.label": "Invented", "sex.label": "Total",
                                     **item})
            return "﻿" + buffer.getvalue()
        raise AssertionError(f"unexpected URL: {url}")


AGE15 = "AGE_YTHADULT_YGE15"
AGE25 = "AGE_YTHADULT_YGE25"
ECO = "Economic activity (Broad sector): "
STE = "Status in employment (ICSE-93): "
# The invented answers of TST 2024. EAP_DWAP has 2023 only (the year
# fallback), and SE.SEC.CUAT.UP.ZS has 2022 only.
WDI = {"SP.POP.TOTL": [(2024, 1_000_000.0)], "SP.POP.1564.TO": [(2024, 600_000.0)],
       "SP.POP.65UP.TO": [(2024, 100_000.0)], "SL.UEM.TOTL.ZS": [(2024, 4.0)],
       "SL.EMP.TOTL.SP.ZS": [(2024, 60.0)], "SE.PRM.CUAT.ZS": [(2024, 80.0)],
       "SE.SEC.CUAT.UP.ZS": [(2022, 40.0)], "SL.AGR.EMPL.ZS": [(2024, 30.0)],
       "SL.IND.EMPL.ZS": [(2024, 20.0)], "SL.SRV.EMPL.ZS": [(2024, 50.0)],
       "SL.EMP.WORK.ZS": [(2024, 45.0)], "SP.URB.TOTL.IN.ZS": [(2024, 58.0)],
       "SP.POP.TOTL.FE.ZS": [(2024, 50.5)], "SL.FAM.WORK.ZS": [(2024, 8.0)],
       "SL.EMP.MPYR.ZS": [(2024, 3.0)]}
AGG = "Status in employment (Aggregate): "
# The invented status answer of the empstat tests: every ICSE-93 status of
# the labour force survey (total 1,000), the aggregate rows of the same
# answer, and census rows of the same year.
STATUSES = [row("SEX_T", f"STE_ICSE93_{code}", 2024, value, label1=STE + label)
            for code, label, value in (
                ("TOTAL", "Total", 1000.0), ("1", "1. Employees", 450.0),
                ("2", "2. Employers", 30.0), ("3", "3. Own-account workers", 380.0),
                ("4", "4. Members of producers' cooperatives", 10.0),
                ("5", "5. Contributing family workers", 100.0),
                ("6", "6. Workers not classifiable by status", 30.0))] \
    + [row("SEX_T", f"STE_AGGREGATE_{code}", 2024, value, label1=AGG + label)
       for code, label, value in (("TOTAL", "Total", 1000.0), ("EES", "Employees", 450.0),
                                  ("SLF", "Self-employed", 520.0),
                                  ("X", "Workers not classifiable by status", 30.0))] \
    + [row("SEX_T", "STE_ICSE93_TOTAL", 2024, 2000.0, label1=STE + "Total",
           source="PHC - Census"),
       row("SEX_T", "STE_ICSE93_3", 2024, 1500.0, label1=STE + "3. Own-account workers",
           source="PHC - Census")]
EDUCATION = [row("SEX_T", AGE25, 2024, value, classif2=f"EDU_ISCED11_{level}")
             for level, value in (("TOTAL", 1000.0), ("X", 100.0), ("1", 200.0),
                                  ("2", 200.0), ("3", 250.0), ("6", 150.0),
                                  ("9", 100.0))]
OCCUPATIONS = [row("SEX_T", f"OCU_ISCO08_{code}", 2024, value)
               for code, value in (("TOTAL", 500.0), ("0", 5.0), ("1", 25.0),
                                   ("2", 50.0), ("9", 100.0), ("X", 20.0))] \
    + [row("SEX_T", "OCU_ISCO08_TOTAL", 2024, 900.0, source="PHC - Census"),
       row("SEX_T", "OCU_ISCO08_1", 2024, 300.0, source="PHC - Census")]
# CHANGED (2026-10-25, benchmark counts): the four count series of lstatus
# (thousands, invented); the labor force has 2023 too.
ILOSTAT = {
    "UNE_DEAP_SEX_AGE_RT_A": [row("SEX_T", AGE15, 2024, 5.0)],
    "EMP_DWAP_SEX_AGE_RT_A": [row("SEX_T", AGE15, 2024, 58.0)],
    "EAP_DWAP_SEX_AGE_RT_A": [row("SEX_T", AGE15, 2023, 62.0)],
    "EMP_TEMP_SEX_AGE_NB_A": [row("SEX_T", AGE15, 2024, 580.0)],
    "UNE_TUNE_SEX_AGE_NB_A": [row("SEX_T", AGE15, 2024, 30.5)],
    "EAP_TEAP_SEX_AGE_NB_A": [row("SEX_T", AGE15, 2024, 610.5),
                              row("SEX_T", AGE15, 2023, 600.0)],
    "POP_XWAP_SEX_AGE_NB_A": [row("SEX_T", AGE15, 2024, 1000.0)],
    "POP_XWAP_SEX_AGE_EDU_NB_A": EDUCATION,
    "EMP_TEMP_SEX_OCU_NB_A": OCCUPATIONS,
    "EMP_TEMP_SEX_ECO_NB_A": [row("SEX_T", f"ECO_SECTOR_{code}", 2024, value,
                                  label1=ECO + label)
                              for code, label, value in (
                                  ("TOTAL", "Total", 400.0), ("AGR", "Agriculture", 120.0),
                                  ("IND", "Industry", 80.0), ("SER", "Services", 200.0))],
    "EMP_TEMP_SEX_STE_NB_A": [row("SEX_T", f"STE_ICSE93_{code}", 2024, value,
                                  label1=STE + label)
                              for code, label, value in (("TOTAL", "Total", 400.0),
                                                         ("1", "1. Employees", 180.0))],
}


def fetch(root: Path, opener, **options):
    with contextlib.redirect_stdout(io.StringIO()):
        return benchmarks.build_cache(root, country="TST", year=2024, opener=opener,
                                      consented=True, **options)


def series(cache, key):
    return cache[shortlist.BLOCK]["series"][key]


def values(entry):
    return {name: (cell or {}).get("value") for name, cell in entry["rows"].items()}


class TheFetchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_the_full_fetch_keeps_each_stored_series(self):
        opener = Opener(wdi=WDI, ilostat=ILOSTAT)
        result = fetch(self.root, opener)
        cache = result["cache"]
        # (W) The WDI series come from the one WDI request, with their years.
        wdi = [url for url in opener.urls if "api.worldbank.org" in url]
        self.assertEqual(1, len(wdi))
        for ind in shortlist.wdi_ids():
            self.assertIn(ind, wdi[0])
        self.assertEqual({"unemployment_rate": 4.0},
                         values(series(cache, "WDI SL.UEM.TOTL.ZS")))
        entry = series(cache, "WDI SE.SEC.CUAT.UP.ZS")
        self.assertEqual(("found", 2022, 40.0), (entry["status"], entry["year"],
                                                 entry["rows"]["at_least_5"]["value"]))
        # The counts of the rates of ROW_DEFINITIONS do not change.
        self.assertEqual(9, result["counts"]["wdi"][1])
        # (W) The ILOSTAT rows of ROW_DEFINITIONS serve their stored series
        # with no second request.
        # CHANGED (2026-10-25, benchmark counts): UNE_DEAP_SEX_AGE_RT_A is no
        # stored series now; the four lstatus counts replace it. It was
        # {"unemployment_rate": 5.0}. Owner, 2026-10-25: "So can we pull the
        # counts instead of the percent".
        self.assertNotIn("ILOSTAT UNE_DEAP_SEX_AGE_RT_A", cache[shortlist.BLOCK]["series"])
        self.assertEqual({"agriculture": 30.0, "industry": 20.0, "services": 50.0},
                         values(series(cache, "ILOSTAT EMP_TEMP_SEX_ECO_NB_A")))
        # CHANGED (2026-10-08, empstat benchmark): the empstat series of
        # ILOSTAT is in the counts form with a row for each GLD code. It was
        # {"wage": 45.0} from the row share_paid_employee. The wage value
        # stays 45.0 (180 of 400); the answer holds no other status, so the
        # other rows have no value. Owner, 2026-10-08: "why ILOStat estimates
        # only showing paid employee, how about self-employed, etc???".
        self.assertEqual({"wage": 45.0, "non_paid": None, "employer": None,
                          "self_employed": None, "other": None},
                         values(series(cache, "ILOSTAT EMP_TEMP_SEX_STE_NB_A")))
        # (W) Four requests of their own, after the others, in the form with
        # the codes, with the fixed filters and no survey data.
        # CHANGED (2026-10-08, empstat benchmark): five requests of their own,
        # not four: the empstat series of ILOSTAT is the fifth. The total was
        # 1 + 6 + 4.
        own = [url for url in opener.urls if "type=both" in url]
        # CHANGED (2026-10-25, benchmark counts): seven requests of their own,
        # not five: the four lstatus counts replace the two rate requests
        # (EMP_DWAP_SEX_AGE_RT_A, EAP_DWAP_SEX_AGE_RT_A). The total was 1 + 6
        # + 5, and the education, occupation and status requests were own[2],
        # own[3] and own[4]. Owner, 2026-10-25: "So can we pull the counts
        # instead of the percent".
        # CHANGED (2026-11-14, industry counts): eight requests of their own,
        # not seven: the industry series of ILOSTAT is a "counts" series now,
        # with a request of its own in code form. It was 7, [-7:] and 1 + 6 + 7.
        # The industry, occupation and status requests are own[5], own[6] and
        # own[7]. The status request was own[6].
        self.assertEqual(8, len(own))
        self.assertEqual(own, opener.urls[-8:])
        self.assertEqual(1 + 6 + 8, result["requests"])
        self.assertEqual(0, result["failed_requests"])
        self.assertIn("id=EMP_TEMP_SEX_AGE_NB_A&ref_area=TST&timefrom=2019"
                      "&timeto=2029&type=both&format=.csv&sex=SEX_T"
                      "&classif1=AGE_YTHADULT_YGE15", own[0])
        self.assertIn("id=POP_XWAP_SEX_AGE_NB_A&", own[3])
        self.assertIn("id=POP_XWAP_SEX_AGE_EDU_NB_A&ref_area=TST&timefrom=2019"
                      "&timeto=2029&type=both&format=.csv&sex=SEX_T"
                      "&classif1=AGE_YTHADULT_YGE25", own[4])
        # CHANGED (2026-11-14, industry counts): two more asserts: the
        # industry request is own[5], and the status request own[7] has the
        # fixed filters too.
        self.assertIn("id=EMP_TEMP_SEX_ECO_NB_A&", own[5])
        self.assertTrue(own[5].endswith("type=both&format=.csv&sex=SEX_T"))
        self.assertTrue(own[6].endswith("type=both&format=.csv&sex=SEX_T"))
        self.assertIn("id=EMP_TEMP_SEX_STE_NB_A&", own[7])
        self.assertTrue(own[7].endswith("type=both&format=.csv&sex=SEX_T"))
        # (C) The replaced rate series get no request.
        self.assertFalse(any("EMP_DWAP" in url or "EAP_DWAP" in url for url in opener.urls))
        # (W) The counts of their own, as whole people, with each year of the
        # window. The labor force has 2023 too.
        entry = series(cache, "ILOSTAT EAP_TEAP_SEX_AGE_NB_A")
        self.assertEqual(("found", 2024), (entry["status"], entry["year"]))
        self.assertEqual({"2023": 600_000, "2024": 610_500},
                         {used: cell["value"] for used, cell in entry["by_year"].items()})
        # The cache keeps it, and count_table reads it back: the rates come
        # from the counts. By hand: unemployed 30,500 of a labor force of
        # 610,500 is 4.996 percent; the employed 580,000 of 1,000,000 is 58.0.
        saved = benchmarks.read_cache(benchmarks.cache_path(self.root))
        self.assertTrue(shortlist.held(saved))
        self.assertTrue(shortlist.counts_held(saved))
        table = shortlist.count_table(saved, "lstatus", 2024, 5)
        self.assertEqual((2024, 1_000_000, 389_500),
                         (table["year"], table["total"], table["rows"]["outside"]))
        self.assertAlmostEqual(100 * 30_500 / 610_500, table["shares"]["unemployment_rate"])
        self.assertAlmostEqual(58.0, table["shares"]["employment_to_population"])

    def test_education_is_isced_1_to_8_and_3_to_8_over_the_stated_levels(self):
        cache = fetch(self.root, Opener(wdi=WDI, ilostat=ILOSTAT))["cache"]
        entry = series(cache, "ILOSTAT POP_XWAP_SEX_AGE_EDU_NB_A")
        # By hand: the total less level 9 (not stated) is 1000 - 100 = 900.
        # Level 1 to 8: 200 + 200 + 250 + 150 = 800, 88.9 percent. Level 3
        # to 8: 250 + 150 = 400, 44.4 percent.
        self.assertEqual({"at_least_3": round(100 * 800 / 900, 1),
                          "at_least_5": round(100 * 400 / 900, 1)}, values(entry))
        # (C) Level 9 and no schooling (X) are not a level of the shares: over
        # the whole total the shares would be 80.0 and 40.0.
        self.assertNotEqual(80.0, values(entry)["at_least_3"])
        self.assertNotEqual(40.0, values(entry)["at_least_5"])

    def test_isco_0_is_occup_10_and_the_first_source_of_the_year_counts(self):
        cache = fetch(self.root, Opener(wdi=WDI, ilostat=ILOSTAT))["cache"]
        entry = series(cache, "ILOSTAT EMP_TEMP_SEX_OCU_NB_A")
        shares = values(entry)
        # By hand, over OCU_ISCO08_TOTAL 500 of the labour force survey:
        # ISCO 0 (armed forces) 5 is GLD occup 10 (contract_occup.json).
        self.assertEqual(round(100 * 5 / 500, 1), shares["occup_10"])
        self.assertEqual(round(100 * 25 / 500, 1), shares["occup_1"])
        self.assertEqual(round(100 * 100 / 500, 1), shares["occup_9"])
        # (C) A group with no row has no value, and the 20 of OCU_ISCO08_X
        # (not classified) go to no group.
        self.assertIsNone(shares["occup_3"])
        self.assertNotIn(4.0, shares.values())
        # (C) The census rows of the same year are not mixed in (900, 300).
        self.assertEqual("LFS - Labour Force Survey", entry["data_source"])
        self.assertEqual(10, len(shares))

    def test_empstat_gives_each_gld_code_its_ilostat_share(self):
        # Added (2026-10-08, empstat benchmark). Owner, 2026-10-08: "why
        # ILOStat estimates only showing paid employee, how about
        # self-employed, etc???".
        opener = Opener(wdi=WDI, ilostat={**ILOSTAT, "EMP_TEMP_SEX_STE_NB_A": STATUSES})
        cache = fetch(self.root, opener)["cache"]
        entry = series(cache, "ILOSTAT EMP_TEMP_SEX_STE_NB_A")
        # (W) By hand, over STE_ICSE93_TOTAL 1,000 of the labour force
        # survey: ICSE 1 employees 450 is 1 Paid employee; ICSE 5 family
        # workers 100 is 2 Non-paid employee; ICSE 2 employers 30 is 3
        # Employer; ICSE 3 own-account 380 is 4 Self-employed; ICSE 4
        # cooperatives 10 and ICSE 6 not classifiable 30 are 5 Other.
        self.assertEqual({"wage": 45.0, "non_paid": 10.0, "employer": 3.0,
                          "self_employed": 38.0, "other": 4.0}, values(entry))
        self.assertEqual(("found", 2024, "LFS - Labour Force Survey"),
                         (entry["status"], entry["year"], entry["data_source"]))
        # (C) The aggregate rows are not mixed in: with STE_AGGREGATE_SLF the
        # self-employed share would be 52.0. Code 5 holds ICSE 6 too: without
        # it, it would be 1.0. The census rows of the same year are not used:
        # 1500 of 2000 would be 75.0.
        self.assertNotEqual(52.0, values(entry)["self_employed"])
        self.assertNotEqual(1.0, values(entry)["other"])
        self.assertNotEqual(75.0, values(entry)["self_employed"])
        # (W) One request of the series, with sex=SEX_T and no classif1 filter.
        asked = [url for url in opener.urls if "id=EMP_TEMP_SEX_STE_NB_A&" in url
                 and "type=both" in url]
        self.assertEqual(1, len(asked))
        self.assertNotIn("classif1=", asked[0])
        # (W) The two WDI series of the same statuses come from the one WDI
        # request.
        self.assertEqual({"non_paid": 8.0}, values(series(cache, "WDI SL.FAM.WORK.ZS")))
        self.assertEqual({"employer": 3.0}, values(series(cache, "WDI SL.EMP.MPYR.ZS")))
        self.assertEqual({"wage": 45.0}, values(series(cache, "WDI SL.EMP.WORK.ZS")))
        wdi = [url for url in opener.urls if "api.worldbank.org" in url]
        self.assertEqual(1, len(wdi))
        self.assertIn("SL.FAM.WORK.ZS", wdi[0])
        self.assertIn("SL.EMP.MPYR.ZS", wdi[0])
        # (W) stored() reads the five rows back.
        read = {item["id"]: item for item in shortlist.stored(
            benchmarks.read_cache(benchmarks.cache_path(self.root)), "empstat")}
        self.assertEqual(38.0, read["EMP_TEMP_SEX_STE_NB_A"]["rows"]["self_employed"]["value"])

    def test_a_status_that_ilostat_does_not_publish_has_no_value(self):
        # Added (2026-10-08, empstat benchmark). The answer has no employers
        # (ICSE 2) and no cooperatives or unclassified workers (ICSE 4 and 6).
        held = [item for item in STATUSES
                if item["classif1"] not in {"STE_ICSE93_2", "STE_ICSE93_4", "STE_ICSE93_6"}]
        cache = fetch(self.root, Opener(wdi=WDI, ilostat={
            **ILOSTAT, "EMP_TEMP_SEX_STE_NB_A": held}))["cache"]
        entry = series(cache, "ILOSTAT EMP_TEMP_SEX_STE_NB_A")
        # (C) No count gives no value, never a zero.
        self.assertIsNone(entry["rows"]["employer"])
        self.assertIsNone(entry["rows"]["other"])
        # (W) The published statuses keep their shares over the same total.
        self.assertEqual({"wage": 45.0, "non_paid": 10.0, "employer": None,
                          "self_employed": 38.0, "other": None}, values(entry))
        self.assertEqual("found", entry["status"])
        # (C) An answer with no status row and a total has no value at all.
        cache = fetch(self.root, Opener(wdi=WDI, ilostat={
            **ILOSTAT, "EMP_TEMP_SEX_STE_NB_A": [STATUSES[0]]}))["cache"]
        self.assertEqual("none", series(cache, "ILOSTAT EMP_TEMP_SEX_STE_NB_A")["status"])

    def test_a_benchmarks_json_with_one_empstat_row_still_loads(self):
        # Added (2026-10-08, empstat benchmark). A block of before this change:
        # the ILOSTAT empstat entry has the row "wage" only, and the two new
        # WDI series are not in it. The values are invented.
        old = {"year": 2024, "sources": {}, shortlist.BLOCK: {"urls": [], "series": {
            "WDI SL.EMP.WORK.ZS": {"status": "found", "year": 2024,
                                   "rows": {"wage": {"value": 45.0, "year": 2024}}},
            "ILOSTAT EMP_TEMP_SEX_STE_NB_A": {
                "status": "found", "year": 2023,
                "rows": {"wage": {"value": 44.0, "year": 2023}}}}}}
        found = {item["id"]: item for item in shortlist.stored(old, "empstat")}
        # (W) The old values still read, with their years.
        self.assertEqual(({"value": 45.0, "year": 2024}, "found"),
                         (found["SL.EMP.WORK.ZS"]["rows"]["wage"],
                          found["SL.EMP.WORK.ZS"]["status"]))
        ilo = found["EMP_TEMP_SEX_STE_NB_A"]
        self.assertEqual(("found", {"value": 44.0, "year": 2023}),
                         (ilo["status"], ilo["rows"]["wage"]))
        # (C) The rows that the old fetch did not keep have no value, and the
        # new WDI series that it did not ask for have none.
        self.assertEqual([None] * 4, [ilo["rows"][name] for name in
                                      ("non_paid", "employer", "self_employed", "other")])
        self.assertEqual("none", found["SL.FAM.WORK.ZS"]["status"])
        self.assertEqual("none", found["SL.EMP.MPYR.ZS"]["status"])
        # (W) The next fetch writes the new rows over the old file.
        path = benchmarks.cache_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(old), encoding="utf-8")
        fetch(self.root, Opener(wdi=WDI, ilostat={**ILOSTAT,
                                                  "EMP_TEMP_SEX_STE_NB_A": STATUSES}))
        saved = benchmarks.read_cache(path)
        found = {item["id"]: item for item in shortlist.stored(saved, "empstat")}
        self.assertEqual(38.0, found["EMP_TEMP_SEX_STE_NB_A"]["rows"]["self_employed"]["value"])
        self.assertEqual(3.0, found["SL.EMP.MPYR.ZS"]["rows"]["employer"]["value"])

    def test_a_failed_request_of_a_stored_series_counts(self):
        # CHANGED (2026-10-25, benchmark counts): the refused series is the
        # count series EMP_TEMP_SEX_AGE_NB_A. It was the rate series
        # EMP_DWAP_SEX_AGE_RT_A, which is no stored series now.
        ilostat = {**ILOSTAT, "EMP_TEMP_SEX_OCU_NB_A": OSError("HTTP Error 502"),
                   "EMP_TEMP_SEX_AGE_NB_A": ValueError(
                       "the ILOSTAT API refused the request: invalid dataset")}
        result = fetch(self.root, Opener(wdi=WDI, ilostat=ilostat))
        cache = result["cache"]
        # (C) The failed request is a failed request of the fetch, so the
        # next run asks the fetch question again.
        self.assertEqual("failed", series(cache, "ILOSTAT EMP_TEMP_SEX_OCU_NB_A")["status"])
        self.assertEqual(1, cache["failed_requests"])
        self.assertEqual(2, result["failed_requests"])
        # (W) A refusal of the API is an answer: no value, no failure.
        self.assertEqual("none", series(cache, "ILOSTAT EMP_TEMP_SEX_AGE_NB_A")["status"])
        # (C) A failed request of a row of ROW_DEFINITIONS fails its stored
        # series too.
        ilostat = {**ILOSTAT, "EMP_TEMP_SEX_ECO_NB_A": OSError("off")}
        cache = fetch(self.root, Opener(wdi=WDI, ilostat=ilostat))["cache"]
        self.assertEqual("failed", series(cache, "ILOSTAT EMP_TEMP_SEX_ECO_NB_A")["status"])

        # (W) A failed request of another row of the same series (the
        # unemployment rate of men) leaves the stored total rate as it is.
        # CHANGED (2026-10-25, benchmark counts): the stored lstatus series
        # are the counts, with requests of their own, so the failed rate
        # request of men leaves the stored counts as they are. It asserted the
        # stored rate {"unemployment_rate": 5.0} of UNE_DEAP_SEX_AGE_RT_A.
        class MenDown(Opener):
            def __call__(self, url):
                if "UNE_DEAP" in url and "sex=SEX_M" in url:
                    raise OSError("HTTP Error 502")
                return super().__call__(url)

        cache = fetch(self.root, MenDown(wdi=WDI, ilostat=ILOSTAT))["cache"]
        self.assertEqual(1, cache["failed_requests"])
        self.assertEqual("found", series(cache, "ILOSTAT UNE_TUNE_SEX_AGE_NB_A")["status"])
        # (C) A failed WDI request fails every WDI series.
        cache = fetch(self.root, Opener(wdi={"SP.POP.TOTL": [(2024, 1.0)]},
                                        ilostat=ILOSTAT))["cache"]
        self.assertEqual("none", series(cache, "WDI SP.URB.TOTL.IN.ZS")["status"])

        class Down(Opener):
            def __call__(self, url):
                if "api.worldbank.org" in url:
                    raise OSError("HTTP Error 502")
                return super().__call__(url)

        cache = fetch(self.root, Down(ilostat=ILOSTAT))["cache"]
        self.assertEqual("failed", series(cache, "WDI SP.URB.TOTL.IN.ZS")["status"])

    def test_a_fetch_that_names_its_rows_keeps_no_stored_series(self):
        opener = Opener(wdi=WDI, ilostat=ILOSTAT)
        result = fetch(self.root, opener, rows=["unemployment_rate"])
        # (C) No block and no request of a stored series.
        self.assertNotIn(shortlist.BLOCK, result["cache"])
        self.assertFalse(any("type=both" in url for url in opener.urls))
        self.assertNotIn("SP.URB.TOTL.IN.ZS", opener.urls[0])
        self.assertFalse(shortlist.held(result["cache"]))

    def test_a_hand_edit_that_is_not_a_number_is_no_value(self):
        cache = fetch(self.root, Opener(wdi=WDI, ilostat=ILOSTAT))["cache"]
        cache[shortlist.BLOCK]["series"]["WDI SP.URB.TOTL.IN.ZS"]["rows"]["urban"][
            "value"] = "junk"
        found = shortlist.stored(cache, "urban")
        # (C) The edit gives no value, and the series has no value.
        self.assertEqual("none", found[0]["status"])
        self.assertIsNone(found[0]["rows"]["urban"])
        # (W) A numeric string counts, as in read_cache.
        cache[shortlist.BLOCK]["series"]["WDI SP.URB.TOTL.IN.ZS"]["rows"]["urban"][
            "value"] = "57.5"
        self.assertEqual(57.5, shortlist.stored(cache, "urban")[0]["rows"]["urban"]["value"])
        # (C) A cache with no block gives None.
        self.assertIsNone(shortlist.stored({"sources": {}}, "urban"))


class TheTableTests(unittest.TestCase):
    def test_every_measure_has_a_series_and_every_series_a_measure(self):
        for variable in shortlist.VARIABLES:
            names = {name for name, _label, _spec in shortlist.measure_rows(variable)}
            served = {name for item in shortlist.series_of(variable)
                      for name in item["rows"]}
            with self.subTest(variable=variable):
                self.assertEqual(names, served)

    def test_the_pairings_of_the_brief(self):
        def ids(variable):
            return [(item["source"], item["id"]) for item in shortlist.series_of(variable)]

        # CHANGED (2026-10-25, benchmark counts): the four count series of
        # ILOSTAT in place of the three rate series. Owner, 2026-10-25: "So
        # can we pull the counts instead of the percent".
        self.assertEqual([("WDI", "SL.UEM.TOTL.ZS"), ("WDI", "SL.EMP.TOTL.SP.ZS"),
                          ("ILOSTAT", "EMP_TEMP_SEX_AGE_NB_A"),
                          ("ILOSTAT", "UNE_TUNE_SEX_AGE_NB_A"),
                          ("ILOSTAT", "EAP_TEAP_SEX_AGE_NB_A"),
                          ("ILOSTAT", "POP_XWAP_SEX_AGE_NB_A")], ids("lstatus"))
        self.assertEqual([("ILOSTAT", "EMP_TEMP_SEX_OCU_NB_A")], ids("occup"))
        self.assertEqual([("WDI", "SP.URB.TOTL.IN.ZS")], ids("urban"))
        self.assertEqual([("WDI", "SP.POP.TOTL.FE.ZS")], ids("male"))
        rows = dict((name, spec) for name, _label, spec in shortlist.measure_rows("lstatus"))
        self.assertEqual({"codes": [2], "among": [1, 2], "age_min": 15},
                         rows["unemployment_rate"])
        occupations = shortlist.series_of("occup")[0]["rows"]
        self.assertEqual(("OCU_ISCO08_0",), occupations["occup_10"])
        self.assertEqual(("OCU_ISCO08_1",), occupations["occup_1"])
        # weight is not in the shortlist: its card keeps the populations.
        self.assertNotIn("weight", shortlist.VARIABLES)

    def test_the_empstat_pairing_is_every_gld_code(self):
        # Added (2026-10-08, empstat benchmark). The labels of
        # contract_empstat.json, and the pairing of the GLD validation code
        # (external.py ICSE_TO_EMPSTAT).
        rows = shortlist.measure_rows("empstat")
        self.assertEqual(["1 Paid employee", "2 Non-paid employee", "3 Employer",
                          "4 Self-employed", "5 Other"], [label for _k, label, _s in rows])
        self.assertEqual([[1], [2], [3], [4], [5]], [spec["codes"] for _k, _l, spec in rows])
        self.assertTrue(all(spec["among"] is None and spec["age_min"] == 15
                            for _k, _l, spec in rows))
        self.assertEqual([("WDI", "SL.EMP.WORK.ZS"), ("WDI", "SL.FAM.WORK.ZS"),
                          ("WDI", "SL.EMP.MPYR.ZS"), ("ILOSTAT", "EMP_TEMP_SEX_STE_NB_A")],
                         [(item["source"], item["id"])
                          for item in shortlist.series_of("empstat")])
        ilo = shortlist.series_of("empstat")[3]
        self.assertEqual(("counts", "classif1", "STE_ICSE93_TOTAL", ()),
                         (ilo["fetch"], ilo["dimension"], ilo["total"], ilo["unstated"]))
        self.assertEqual({"wage": ("STE_ICSE93_1",), "non_paid": ("STE_ICSE93_5",),
                          "employer": ("STE_ICSE93_2",), "self_employed": ("STE_ICSE93_3",),
                          "other": ("STE_ICSE93_4", "STE_ICSE93_6")}, ilo["rows"])
        self.assertIn(ilo, shortlist.own_requests())
        # (C) WDI SL.EMP.SELF.ZS holds employers and family workers too, so it
        # is not code 4.
        self.assertNotIn("SL.EMP.SELF.ZS", [item["id"] for item in shortlist.SERIES])
        # (C) Only the empstat series of ILOSTAT leaves out a row with no value.
        self.assertEqual([("empstat", "EMP_TEMP_SEX_STE_NB_A")],
                         [(item["variable"], item["id"]) for item in shortlist.SERIES
                          if item.get("skip_empty")])

    def test_the_other_variables_do_not_change(self):
        # Added (2026-10-08, empstat benchmark): the keys of the measures and
        # the series of every other variable, as on harmonization-2 at 8269f5b.
        keys = {variable: [key for key, _label, _spec in shortlist.measure_rows(variable)]
                for variable in shortlist.VARIABLES if variable != "empstat"}
        self.assertEqual({
            "lstatus": ["unemployment_rate", "employment_to_population",
                        "labor_force_participation"],
            "educat7": ["at_least_3", "at_least_5"],
            "industrycat10": ["agriculture", "industry", "services"],
            "occup": [f"occup_{code}" for code in range(1, 11)],
            "urban": ["urban"], "male": ["female"]}, keys)
        # CHANGED (2026-10-25, benchmark counts): lstatus has the four count
        # series of ILOSTAT in place of UNE_DEAP_SEX_AGE_RT_A,
        # EMP_DWAP_SEX_AGE_RT_A and EAP_DWAP_SEX_AGE_RT_A. The other
        # variables do not change.
        self.assertEqual(
            ["WDI SL.UEM.TOTL.ZS", "WDI SL.EMP.TOTL.SP.ZS", "ILOSTAT EMP_TEMP_SEX_AGE_NB_A",
             "ILOSTAT UNE_TUNE_SEX_AGE_NB_A", "ILOSTAT EAP_TEAP_SEX_AGE_NB_A",
             "ILOSTAT POP_XWAP_SEX_AGE_NB_A",
             "WDI SE.PRM.CUAT.ZS", "WDI SE.SEC.CUAT.UP.ZS",
             "ILOSTAT POP_XWAP_SEX_AGE_EDU_NB_A", "WDI SL.AGR.EMPL.ZS", "WDI SL.IND.EMPL.ZS",
             "WDI SL.SRV.EMPL.ZS", "ILOSTAT EMP_TEMP_SEX_ECO_NB_A",
             "ILOSTAT EMP_TEMP_SEX_OCU_NB_A", "WDI SP.URB.TOTL.IN.ZS",
             "WDI SP.POP.TOTL.FE.ZS"],
            [shortlist.key(item) for item in shortlist.SERIES if item["variable"] != "empstat"])


if __name__ == "__main__":
    unittest.main()
