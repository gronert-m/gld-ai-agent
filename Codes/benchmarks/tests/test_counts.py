"""The counts of the stored series: the parse of the real ILOSTAT answers and
the ILOSTAT side of the count tables (shortlist.count_values, counts_values,
count_table, counts_held).

Added (2026-10-25, benchmark counts). Owner, 2026-10-25: "So can we pull the
counts instead of the percent", "Even for education, can we disaggregate the
one from ILO, the typology for education?" and the scope "lstatus, educat7,
empstat". The spec is gld-designs/benchmark-counts/SPEC.md (section 4, items
5, 7 and 8).

The ILOSTAT answers are the real GEO 2024 answers in fixtures/ilostat_geo_2024
(public aggregates, in thousands). The WDI answers and the rows that a test
adds are invented. The module refuses a network socket, so no test touches
the network. (C) marks a test that a check stops a fault, (W) a test that
correct work gets through.
"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmarks  # noqa: E402
import ilostat_fixtures as ilo  # noqa: E402
import shortlist  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a count test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


# An invented WDI answer with the population, so the fetch has no failed
# request and needs no ILOSTAT population.
WDI = {"SP.POP.TOTL": [(2024, 3_700_000.0)], "SP.POP.1564.TO": [(2024, 2_400_000.0)],
       "SP.POP.65UP.TO": [(2024, 600_000.0)]}


def fetch(root: Path, opener) -> dict:
    with contextlib.redirect_stdout(io.StringIO()):
        return benchmarks.build_cache(root, country="GEO", year=2024, opener=opener,
                                      consented=True)


def entry(cache, series_id):
    return cache[shortlist.BLOCK]["series"][f"ILOSTAT {series_id}"]


class TheParseTests(unittest.TestCase):
    """Item 7: the parsers read the real ILOSTAT answers."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_the_four_lstatus_counts_are_the_published_thousands_in_people(self):
        cache = fetch(self.root, ilo.Opener(wdi=WDI))["cache"]
        # (W) By hand from the CSV files, SEX_T and AGE_YTHADULT_YGE15, 2024:
        # 1821.308, 146.968, 1968.276 and 2975.247 thousand.
        for series_id, people in (("EMP_TEMP_SEX_AGE_NB_A", 1_821_308),
                                  ("UNE_TUNE_SEX_AGE_NB_A", 146_968),
                                  ("EAP_TEAP_SEX_AGE_NB_A", 1_968_276),
                                  ("POP_XWAP_SEX_AGE_NB_A", 2_975_247)):
            with self.subTest(series=series_id):
                found = entry(cache, series_id)
                self.assertEqual(("found", 2024, "BA:13950"),
                                 (found["status"], found["year"], found["data_source"]))
                self.assertEqual(people, found["by_year"]["2024"]["value"])
                self.assertEqual({"2022", "2023", "2024"}, set(found["by_year"]))
        self.assertEqual(1_776_284, entry(cache, "EMP_TEMP_SEX_AGE_NB_A")["by_year"][
            "2023"]["value"])

    def test_a_row_of_another_age_group_is_passed_over(self):
        series = next(item for item in shortlist.SERIES
                      if item["id"] == "EMP_TEMP_SEX_AGE_NB_A")
        # (W) The whole file in reverse order, as an answer with no filter
        # whose first row is of another group: the row of SEX_T and age 15+
        # gives the count.
        whole = list(reversed(ilo.rows("EMP_TEMP_SEX_AGE_NB_A")))
        found = shortlist.count_values(series, whole, 2024, 5)
        self.assertEqual(1_821_308, found["by_year"]["2024"]["value"])
        # (C) With no filter, the first row of 2024 is of another group.
        loose = shortlist.count_values({**series, "filters": {}}, whole, 2024, 5)
        self.assertNotEqual(1_821_308, loose["by_year"]["2024"]["value"])
        edu = next(item for item in shortlist.SERIES
                   if item["id"] == "POP_XWAP_SEX_AGE_EDU_NB_A")
        whole = shortlist.counts_values(edu, ilo.rows("POP_XWAP_SEX_AGE_EDU_NB_A"), 2024, 5)
        asked = shortlist.counts_values(edu, [
            row for row in ilo.rows("POP_XWAP_SEX_AGE_EDU_NB_A")
            if row["sex"] == "SEX_T" and row["classif1"] == "AGE_YTHADULT_YGE25"], 2024, 5)
        # (W) The same counts with or without the filter of the API.
        self.assertEqual(asked, whole)
        # (C) Over age 15+ the total would be 2,975,247.
        self.assertEqual(2_590_616, whole["counts"]["EDU_ISCED11_TOTAL"])

    def test_education_keeps_each_isced_level(self):
        cache = fetch(self.root, ilo.Opener(wdi=WDI))["cache"]
        counts = entry(cache, "POP_XWAP_SEX_AGE_EDU_NB_A")["counts"]
        # (W) By hand from ilo_edu.csv, SEX_T, AGE_YTHADULT_YGE25, 2024.
        self.assertEqual({"EDU_ISCED11_TOTAL": 2_590_616, "EDU_ISCED11_X": 10_143,
                          "EDU_ISCED11_0": 350, "EDU_ISCED11_1": 24_631,
                          "EDU_ISCED11_2": 132_936, "EDU_ISCED11_3": 1_052_796,
                          "EDU_ISCED11_4": 496_631, "EDU_ISCED11_6": 226_721,
                          "EDU_ISCED11_7": 632_906, "EDU_ISCED11_8": 13_502},
                         {code: value for code, value in counts.items()
                          if code.startswith("EDU_ISCED11_")})
        # (C) Georgia publishes no level 5.
        self.assertNotIn("EDU_ISCED11_5", counts)

    def test_status_keeps_each_icse_group(self):
        cache = fetch(self.root, ilo.Opener(wdi=WDI))["cache"]
        counts = entry(cache, "EMP_TEMP_SEX_STE_NB_A")["counts"]
        # (W) By hand from ilo_ste.csv, SEX_T, 2024. ICSE-93 group 4 is not
        # published.
        self.assertEqual({"STE_ICSE93_TOTAL": 1_821_308, "STE_ICSE93_1": 960_393,
                          "STE_ICSE93_2": 44_258, "STE_ICSE93_3": 312_583,
                          "STE_ICSE93_5": 84_633, "STE_ICSE93_6": 419_440},
                         {code: value for code, value in counts.items()
                          if code.startswith("STE_ICSE93_")})
        # The shares of before do not change (counts_values).
        rows = entry(cache, "EMP_TEMP_SEX_STE_NB_A")["rows"]
        self.assertEqual(52.7, rows["wage"]["value"])
        self.assertEqual(23.0, rows["other"]["value"])


class TheTableTests(unittest.TestCase):
    """The ILOSTAT side of the three count tables (items 5 and 7)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def table(self, variable, opener=None):
        cache = fetch(self.root, opener or ilo.Opener(wdi=WDI))["cache"]
        return shortlist.count_table(cache, variable, 2024, benchmarks.YEAR_WINDOW)

    def test_lstatus(self):
        table = self.table("lstatus")
        # (W) Outside the labor force is the working-age population less the
        # labor force: 2,975,247 - 1,968,276 = 1,006,971.
        self.assertEqual(("found", 2024, 2_975_247), (table["status"], table["year"],
                                                      table["total"]))
        self.assertEqual({"employed": 1_821_308, "unemployed": 146_968,
                          "outside": 1_006_971}, table["rows"])
        # The rates from the counts: 146,968 / 1,968,276 = 7.467;
        # 1,821,308 / 2,975,247 = 61.216; 1,968,276 / 2,975,247 = 66.155.
        self.assertEqual((7.5, 61.2, 66.2), tuple(round(table["shares"][key], 1) for key in (
            "unemployment_rate", "employment_to_population", "labor_force_participation")))
        self.assertEqual(["EMP_TEMP_SEX_AGE_NB_A", "UNE_TUNE_SEX_AGE_NB_A",
                          "EAP_TEAP_SEX_AGE_NB_A", "POP_XWAP_SEX_AGE_NB_A"], table["ids"])

    def test_educat7_level_5_absent_is_0_and_level_9_has_a_row(self):
        table = self.table("educat7")
        # (W) ISCED 5 is absent: the row 4-5 is level 4 only, 496,631.
        self.assertEqual({"less_than_primary": 10_493, "primary": 157_567,
                          "upper_secondary": 1_052_796, "post_secondary": 496_631,
                          "bachelor": 873_129}, table["rows"])
        self.assertEqual(2_590_616, table["total"])
        # (C) No level 9 in the answer: no "level not stated" row.
        self.assertEqual({}, table["extra"])
        # (W) An invented level 9 of 12.5 thousand, with the published total
        # 12.5 thousand higher, gets its own row, and it stays in the total.
        # It leaves the shares of the stated levels: levels 3 to 8 are
        # 2,422,556 over 2,603,116 - 12,500.
        def row(code, value):
            return {"ref_area": "GEO", "source": "BA:13950",
                    "indicator": "POP_XWAP_SEX_AGE_EDU_NB", "sex": "SEX_T",
                    "classif1": "AGE_YTHADULT_YGE25", "classif2": code, "time": "2024",
                    "obs_value": value}

        table = self.table("educat7", ilo.Opener(wdi=WDI, extra={
            "POP_XWAP_SEX_AGE_EDU_NB_A": [row("EDU_ISCED11_9", "12.5"),
                                          row("EDU_ISCED11_TOTAL", "2603.116")]}))
        self.assertEqual({"not_stated": 12_500}, table["extra"])
        self.assertEqual(2_603_116, table["total"])
        self.assertAlmostEqual(100 * 2_422_556 / (2_603_116 - 12_500),
                               table["shares"]["at_least_5"])

    def test_empstat_and_group_6(self):
        table = self.table("empstat")
        # (W) other is ICSE 4 (absent) and 6: 419,440. The total is the
        # published STE_ICSE93_TOTAL, 1,821,308 (the sum of the groups is
        # 1,821,307).
        self.assertEqual({"wage": 960_393, "non_paid": 84_633, "employer": 44_258,
                          "self_employed": 312_583, "other": 419_440}, table["rows"])
        self.assertEqual(1_821_308, table["total"])
        self.assertTrue(table["group6"])

    def test_an_answer_with_no_value_gives_no_table(self):
        class Empty(ilo.Opener):
            def __call__(self, url):
                if "UNE_TUNE" in url:
                    self.urls.append(url)
                    return ilo.EMPTY
                return super().__call__(url)

        table = self.table("lstatus", Empty(wdi=WDI))
        # (C) One count with no value: no table, and the status of each series.
        self.assertEqual("none", table["status"])
        self.assertEqual(["found", "none", "found", "found"],
                         [item["status"] for item in table["series"]])

    def test_the_rates_of_a_table_with_a_missing_series(self):
        # Added (2026-10-25, benchmark counts, fix round 3).
        class Empty(ilo.Opener):
            def __call__(self, url):
                if "UNE_TUNE" in url:
                    self.urls.append(url)
                    return ilo.EMPTY
                return super().__call__(url)

        cache = fetch(self.root, Empty(wdi=WDI))["cache"]
        rates = shortlist.part_rates(cache, "lstatus", 2024, benchmarks.YEAR_WINDOW)
        # (W) The unemployed have no value: the two rates over the working-age
        # population stay, from the real counts (61.216 and 66.155).
        self.assertEqual(["employment_to_population", "labor_force_participation"],
                         [rate["key"] for rate in rates])
        self.assertEqual([61.2, 66.2], [round(rate["value"], 1) for rate in rates])
        self.assertEqual([["EMP_TEMP_SEX_AGE_NB_A", "POP_XWAP_SEX_AGE_NB_A"],
                          ["EAP_TEAP_SEX_AGE_NB_A", "POP_XWAP_SEX_AGE_NB_A"]],
                         [rate["ids"] for rate in rates])
        self.assertEqual([2024, 2024], [rate["year"] for rate in rates])
        # (C) A year outside the window gives no rate, and a variable with no
        # "parts" table gives none.
        self.assertEqual([], shortlist.part_rates(cache, "lstatus", 2040,
                                                  benchmarks.YEAR_WINDOW))
        self.assertEqual([], shortlist.part_rates(cache, "empstat", 2024,
                                                  benchmarks.YEAR_WINDOW))
        self.assertEqual([], shortlist.part_rates(None, "lstatus", 2024,
                                                  benchmarks.YEAR_WINDOW))


class TheOldCacheTests(unittest.TestCase):
    """Item 8: a cache from before the counts does not crash, and the next
    fetch writes the counts."""

    def test_an_old_cache_reads_and_the_next_fetch_holds_the_counts(self):
        # A block of before 2026-10-25 (the values are invented): the lstatus
        # rate series, and educat7 and empstat entries with no counts.
        old = {"year": 2024, "sources": {}, shortlist.BLOCK: {"urls": [], "series": {
            "ILOSTAT UNE_DEAP_SEX_AGE_RT_A": {"status": "found", "year": 2024, "rows": {
                "unemployment_rate": {"value": 7.5, "year": 2024}}},
            "ILOSTAT POP_XWAP_SEX_AGE_EDU_NB_A": {"status": "found", "year": 2024, "rows": {
                "at_least_3": {"value": 99.6, "year": 2024}}},
            "ILOSTAT EMP_TEMP_SEX_STE_NB_A": {"status": "found", "year": 2024, "rows": {
                "wage": {"value": 52.7, "year": 2024}}}}}}
        # (C) It holds no counts, so the next run asks the fetch question.
        self.assertFalse(shortlist.counts_held(old))
        for variable in ("lstatus", "educat7", "empstat"):
            self.assertEqual({"held": False},
                             shortlist.count_table(old, variable, 2024, 5))
        # (W) The present rule: stored() reads the rate series of the cache
        # in place of the count series.
        found = {item["id"]: item for item in shortlist.stored(old, "lstatus")}
        self.assertEqual(7.5, found["UNE_DEAP_SEX_AGE_RT_A"]["rows"]["unemployment_rate"][
            "value"])
        self.assertNotIn("EMP_TEMP_SEX_AGE_NB_A", found)
        self.assertEqual(99.6, shortlist.stored(old, "educat7")[2]["rows"]["at_least_3"][
            "value"])
        # (W) A variable with no count table is not touched.
        self.assertIsNone(shortlist.count_table(old, "occup", 2024, 5))
        # (W) The next fetch writes the counts over the old file.
        with tempfile.TemporaryDirectory() as folder:
            path = benchmarks.cache_path(folder)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(old), encoding="utf-8")
            fetch(Path(folder), ilo.Opener(wdi=WDI))
            saved = benchmarks.read_cache(path)
        self.assertTrue(shortlist.counts_held(saved))
        found = [item["id"] for item in shortlist.stored(saved, "lstatus")]
        self.assertIn("EMP_TEMP_SEX_AGE_NB_A", found)
        self.assertNotIn("UNE_DEAP_SEX_AGE_RT_A", found)

    def test_a_block_with_no_series_of_the_table_is_no_value(self):
        # (W) A block with neither the count series nor the rate series of
        # before (a hand-edit) is not a fetch of before: the counts are held,
        # and each count series is no value, as in stored().
        edited = {"year": 2024, "sources": {}, shortlist.BLOCK: {"urls": [], "series": {}}}
        self.assertTrue(shortlist.counts_held(edited))
        table = shortlist.count_table(edited, "lstatus", 2024, 5)
        self.assertEqual(("none", ["none"] * 4), (table["status"], [
            item["status"] for item in table["series"]]))

    def test_a_hand_edit_that_is_not_a_number_is_no_value(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = fetch(Path(folder), ilo.Opener(wdi=WDI))["cache"]
        entry(cache, "EMP_TEMP_SEX_STE_NB_A")["counts"]["STE_ICSE93_3"] = "junk"
        table = shortlist.count_table(cache, "empstat", 2024, 5)
        # (C) The edit gives no count: empstat 4 has no ILOSTAT value.
        self.assertIsNone(table["rows"]["self_employed"])
        # (W) A numeric string counts.
        entry(cache, "EMP_TEMP_SEX_STE_NB_A")["counts"]["STE_ICSE93_3"] = "312583"
        table = shortlist.count_table(cache, "empstat", 2024, 5)
        self.assertEqual(312_583, table["rows"]["self_employed"])


if __name__ == "__main__":
    unittest.main()
