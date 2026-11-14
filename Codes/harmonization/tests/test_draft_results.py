"""The draft results after each fill and the three triggers of code
(draft_results.py, proposal_runtime.bind_draft_dependencies,
section_run.draft_step, shortlist.population_15).

Added (2026-10-28, second look). Owner, 2026-10-28: "Yes, good Lets try to do
everything" and "Ok so all defaults". The design is
gld-designs/second-look/DESIGN-2.md: the draft result, the triggers of
code and the owner's procedure for an ILOSTAT gap.

Every survey row, weight, age, code, ILOSTAT count and WDI value here is
invented. The whole-run tests use the invented survey of run_fixtures. No
test makes a model call or a network call. (C) marks a test that a check
catches the fault, (W) a test that correct work gets through.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import socket
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import draft_results as dr  # noqa: E402
import proposal_runtime  # noqa: E402
import proposal_transport  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import shortlist  # noqa: E402
import stored_compare as sc  # noqa: E402
import survey_run  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a draft test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


REVISION = {"assembly_manifest": {"ref": "assembly-plan.json", "sha256": "a" * 64},
            "assembled_dataset": {"ref": "assembled.dta", "sha256": "b" * 64,
                                  "size": 4096}}
SOURCE = "BA:123 - LFS - Labour Force Survey"


def identity(revision: str) -> dict:
    """An invented complete approval identity."""
    return {"survey_id": "TST_2024_LFS", "input_revision": copy.deepcopy(REVISION),
            "shared_payload_sha256": "c" * 64, "result_revision": revision,
            "approval_scope": proposal_runtime.COMPLETE_APPROVAL_SCOPE}


def drafts_of(approved=None, **columns) -> dr.DraftStore:
    """A draft store with each column as a draft (invented revisions)."""
    store = dr.DraftStore(approved or approved_columns.ApprovedColumns())
    for index, (name, values) in enumerate(columns.items()):
        store.add(name, f"attempt-{name}", values, f"{index:x}".rjust(64, "e"))
    return store


# The invented lstatus of 2,000 people aged 30, each of weight 1,000: 900
# employed (900,000), 100 unemployed (100,000) and 1,000 outside the labor
# force (1,000,000). Ours: unemployment rate 10.0, employment to population
# 45.0, labor force participation 50.0, total aged 15+ 2,000,000. Then 20
# people aged 10, each of weight 500, with no lstatus (outside the age).
LSTATUS = [1] * 900 + [2] * 100 + [3] * 1000 + [None] * 20
WEIGHT = [1000.0] * 2000 + [500.0] * 20
AGE = [30] * 2000 + [10] * 20
MINLABORAGE = [15] * 2020


def count_entry(by_year: dict) -> dict:
    return {"status": "found", "year": min(by_year), "rows": {}, "data_source": SOURCE,
            "by_year": {str(year): {"value": value, "source": SOURCE}
                        for year, value in by_year.items()}}


def lstatus_cache(year: int, *, employed: int, unemployed: int, labor_force: int,
                  population: int, wdi: float | None = None) -> dict:
    """An invented benchmarks.json with the four lstatus count series of
    one ILOSTAT year, and an invented WDI unemployment rate."""
    series = {
        "ILOSTAT EMP_TEMP_SEX_AGE_NB_A": count_entry({year: employed}),
        "ILOSTAT UNE_TUNE_SEX_AGE_NB_A": count_entry({year: unemployed}),
        "ILOSTAT EAP_TEAP_SEX_AGE_NB_A": count_entry({year: labor_force}),
        "ILOSTAT POP_XWAP_SEX_AGE_NB_A": count_entry({year: population}),
    }
    if wdi is not None:
        series["WDI SL.UEM.TOTL.ZS"] = {"status": "found", "year": year, "rows": {
            "unemployment_rate": {"value": wdi, "year": year}}}
    return {"year": year, shortlist.BLOCK: {"urls": [], "series": series}}


def lstatus_drafts(**extra) -> dr.DraftStore:
    return drafts_of(weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS,
                     **extra)


def part(variable, column, drafts, cache, year=2024):
    return dr.ilostat_part(variable, column, drafts, year=year, cache=cache)


def rate_keys(found) -> list:
    return [row["key"] for row in found["gaps"] if row["kind"] == "rate"]


def count_keys(found) -> list:
    return [row["key"] for row in found["gaps"] if row["kind"] == "count"]


class TheYearLimitTests(unittest.TestCase):
    """The year rule: 0.3 points at the survey year plus 1.0 point for each
    year of distance, within 5 years, through stored_compare.compute."""

    def test_one_year_off_a_gap_of_1_5_starts_and_1_0_does_not(self):
        drafts = lstatus_drafts()
        # (C) ILOSTAT 2023 gives an unemployment rate of 8.5 (85,000 of
        # 1,000,000): a gap of 1.5 is above the limit of 1.3.
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2023, employed=915_000, unemployed=85_000, labor_force=1_000_000,
            population=2_000_000))
        self.assertEqual(["unemployment_rate"], rate_keys(found))
        row = found["gaps"][0]
        self.assertEqual((10.0, 8.5, 1.5, 2023, 1, 1.3),
                         (row["ours"], row["ilostat"], row["gap"], row["year"],
                          row["distance"], row["limit"]))
        # (W) The employment to population ratio is 0.75 points off, within
        # 1.3; a count gap one year off starts nothing.
        self.assertEqual([], count_keys(found))
        # (W) A gap of 1.0 one year off starts nothing.
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2023, employed=910_000, unemployed=90_000, labor_force=1_000_000,
            population=2_000_000))
        self.assertEqual([], found["gaps"])

    def test_at_the_survey_year_0_4_starts_and_0_3_does_not(self):
        drafts = lstatus_drafts()
        # The ILO total is 0.5% above ours, so no count row counts.
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2024, employed=908_520, unemployed=96_480, labor_force=1_005_000,
            population=2_010_000))
        # (C) 9.6 against 10.0: a gap of 0.4 is above 0.3.
        self.assertEqual(["unemployment_rate"], rate_keys(found))
        self.assertEqual(0.3, found["gaps"][0]["limit"])
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2024, employed=907_515, unemployed=97_485, labor_force=1_005_000,
            population=2_010_000))
        # (W) 9.7 against 10.0: a gap of 0.3 starts nothing.
        self.assertEqual([], found["gaps"])

    def test_a_count_gap_of_2_percent_with_a_same_total_counts_at_the_survey_year_only(self):
        drafts = lstatus_drafts()
        figures = dict(employed=882_353, unemployed=100_000, labor_force=982_353,
                       population=2_000_000)
        # (C) The same total (2,000,000): employed is 2.0% above ILOSTAT.
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(2024, **figures))
        self.assertIn("employed", count_keys(found))
        employed = next(row for row in found["gaps"] if row["key"] == "employed")
        self.assertEqual((900_000, 882_353, 2.0), (employed["ours"], employed["ilostat"],
                                                   employed["percent"]))
        # (W) The same counts one year off give no count row.
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(2023, **figures))
        self.assertEqual([], count_keys(found))
        # (W) A different total (0.5%) gives no count row at the survey year.
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2024, employed=882_353, unemployed=100_000, labor_force=982_353,
            population=2_010_000))
        self.assertEqual([], count_keys(found))

    def test_the_limit_function(self):
        self.assertEqual(0.3, sc.year_limit(2024, 2024))
        self.assertEqual(1.3, sc.year_limit(2023, 2024))
        self.assertEqual(5.3, sc.year_limit(2029, 2024))
        # (C) 6 years away and an unknown year have no limit.
        self.assertIsNone(sc.year_limit(2018, 2024))
        self.assertIsNone(sc.year_limit(None, 2024))

    def test_a_row_5_years_away_counts_and_6_years_away_does_not(self):
        rate = {"key": "unemployment_rate", "label": "unemployment rate", "ours": 10.0}
        # (C) 5 years: the limit is 5.3, so a gap of 5.4 starts.
        self.assertEqual(1, len(dr.ilostat_gaps(
            "lstatus", [{**rate, "ilo": 4.6, "year": 2019}], None, year=2024,
            weight=dr.DRAFT)))
        # (W) A gap of 5.2 at 5 years starts nothing.
        self.assertEqual([], dr.ilostat_gaps(
            "lstatus", [{**rate, "ilo": 4.8, "year": 2019}], None, year=2024,
            weight=dr.DRAFT))
        # (W) 6 years away starts nothing, whatever the gap.
        self.assertEqual([], dr.ilostat_gaps(
            "lstatus", [{**rate, "ilo": 50.0, "year": 2018}], None, year=2024,
            weight=dr.DRAFT))


class WhatStartsNothingTests(unittest.TestCase):
    """A WDI row, an educat7 gap and a row 6 years away start nothing."""

    def test_a_wdi_row_starts_nothing(self):
        drafts = lstatus_drafts()
        # ILOSTAT equals ours; WDI gives an unemployment rate of 30.0.
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2024, employed=900_000, unemployed=100_000, labor_force=1_000_000,
            population=2_000_000, wdi=30.0))
        self.assertEqual([], found["gaps"])
        # (C) The draft holds no WDI row and no WDI line.
        self.assertFalse(any(group["source"] == "WDI" for group in found["groups"]))
        self.assertNotIn("WDI", json.dumps(found))
        record = {"variable": "lstatus", "ilostat": found, "summary": {"status": "ok"}}
        self.assertEqual([], dr.triggers("lstatus", record, year=2024))

    def test_an_educat7_gap_starts_the_trigger(self):
        educat7 = [7] * 2000 + [None] * 20
        drafts = drafts_of(weight=WEIGHT, age=AGE, ed_mod_age=[6] * 2020, educat7=educat7)
        counts = {"EDU_ISCED11_TOTAL": 2_000_000, "EDU_ISCED11_X": 1_000_000,
                  "EDU_ISCED11_1": 1_000_000, "EDU_ISCED11_3": 0}
        cache = {"year": 2024, shortlist.BLOCK: {"urls": [], "series": {
            "ILOSTAT POP_XWAP_SEX_AGE_EDU_NB_A": {
                "status": "found", "year": 2024, "data_source": SOURCE, "counts": counts,
                "rows": {"at_least_3": {"value": 50.0, "year": 2024},
                         "at_least_5": {"value": 0.0, "year": 2024}}}}}}
        found = part("educat7", educat7, drafts, cache)
        # The educat7 gap is 100 points ...
        shares = {share["key"]: (share["ours"], share["ilo"])
                  for share in found["counts"]["shares"]}
        self.assertEqual((100.0, 0.0), shares["at_least_5"])
        # CHANGED (2026-11-14, second look on educat7): the ILOSTAT trigger
        # now holds educat7 with the same limits. Before, this gap started
        # nothing.
        # (C) ... and starts the trigger: both shares are above the limit.
        self.assertEqual([("rate", "at_least_3"), ("rate", "at_least_5")],
                         [(gap["kind"], gap["key"]) for gap in found["gaps"]])

    def test_an_educat7_count_starts_the_trigger_above_1_percent(self):
        # INVENTED counts. The total is the same as ILOSTAT.
        def counts(primary):
            return {"year": 2024,
                    "total": {"ours": 1_000_000, "ilo": 1_000_000},
                    "rows": [{"key": "primary", "label": "primary",
                              "ours": primary, "ilo": 100_000}]}
        # (C) A count 2% from ILOSTAT starts the trigger.
        found = dr.ilostat_gaps("educat7", [], counts(102_000), year=2024,
                                weight=dr.DRAFT)
        self.assertEqual([("count", "primary", 2.0)],
                         [(gap["kind"], gap["key"], gap["percent"]) for gap in found])
        # (W) A count 0.5% from ILOSTAT starts nothing.
        self.assertEqual([], dr.ilostat_gaps("educat7", [], counts(100_500), year=2024,
                                             weight=dr.DRAFT))

    def test_a_row_6_years_away_starts_nothing(self):
        drafts = lstatus_drafts()
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2018, employed=500_000, unemployed=500_000, labor_force=1_000_000,
            population=2_000_000))
        # (C) The fetch window is 5 years: no table, no rate and no gap.
        self.assertNotIn("counts", found)
        self.assertEqual([], found["groups"])
        self.assertEqual([], found["gaps"])

    def test_no_weight_starts_no_ilostat_trigger(self):
        drafts = drafts_of(age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        found = part("lstatus", LSTATUS, drafts, lstatus_cache(
            2024, employed=500_000, unemployed=500_000, labor_force=1_000_000,
            population=2_000_000))
        # (C) With no weight the shares are counts of people, with the mark
        # "none", and the trigger does not start.
        self.assertEqual(dr.NO_WEIGHT, found["weight"])
        self.assertEqual([], found["gaps"])


class TheSummaryTests(unittest.TestCase):
    """The count and the share of each code, the share with no value in the
    universe, the mean of a number, and the rule of 30 people."""

    def test_a_code_with_fewer_than_30_people_has_no_count(self):
        # Invented: lstatus 1 for 900 people, 2 for 29 people, 3 for 1,000.
        values = [1] * 900 + [2] * 29 + [3] * 1000
        drafts = drafts_of(weight=[1.0] * 1929, age=[30] * 1929, minlaborage=[15] * 1929)
        record = dr.summary("lstatus", values, drafts)
        codes = {row["code"]: row for row in record["codes"]}
        # (C) Code 2 has no row. The hidden group holds 29 people, so code 1,
        # the next smallest, is hidden too. The hidden group then holds 929
        # people, so the total gives no count of a small code.
        self.assertEqual([3], sorted(codes))
        self.assertEqual({"codes": 2, "count": 929, "share": 48.2}, record["hidden"])
        self.assertEqual(1929, record["total"])
        self.assertNotIn(29, [row["count"] for row in record["codes"]])
        # (W) With 30 people, code 2 has its count and its share.
        values = [1] * 900 + [2] * 30 + [3] * 1000
        drafts = drafts_of(weight=[1.0] * 1930, age=[30] * 1930, minlaborage=[15] * 1930)
        record = dr.summary("lstatus", values, drafts)
        self.assertEqual([(1, 900, 46.6), (2, 30, 1.6), (3, 1000, 51.8)],
                         [(row["code"], row["count"], row["share"])
                          for row in record["codes"]])
        self.assertIsNone(record["hidden"])
        self.assertEqual("Employed", record["codes"][0]["label"])

    def test_the_draft_weight_and_the_mark_of_no_weight(self):
        values = [1] * 40 + [0] * 40
        drafts = drafts_of(weight=[3.0] * 40 + [1.0] * 40)
        record = dr.summary("urban", values, drafts)
        # (W) The draft weight: 120 of 160.
        self.assertEqual("draft", record["weight"])
        self.assertEqual([(0, 40, 25.0), (1, 120, 75.0)],
                         sorted((row["code"], row["count"], row["share"])
                                for row in record["codes"]))
        # (C) With no weight, each person counts once, with the mark.
        record = dr.summary("urban", values, drafts_of())
        self.assertEqual(dr.NO_WEIGHT, record["weight"])
        self.assertEqual([(0, 40, 50.0), (1, 40, 50.0)],
                         sorted((row["code"], row["count"], row["share"])
                                for row in record["codes"]))

    def test_the_share_with_no_value_in_the_universe(self):
        # Invented: literacy for 70 people aged 30, ed_mod_age 6. 40 have a
        # value; 30 have none. 10 children aged 3 are outside the universe.
        values = [1] * 30 + [0] * 10 + [None] * 30 + [None] * 10
        ages = [30] * 70 + [3] * 10
        drafts = drafts_of(weight=[1.0] * 80, age=ages, ed_mod_age=[6] * 80)
        record = dr.summary("literacy", values, drafts)
        self.assertEqual(42.9, record["no_value"])
        self.assertIn("ed_mod_age", record["universe"])
        # (C) No value for anyone in the universe: the share is 100.
        record = dr.summary("literacy", [None] * 80, drafts)
        self.assertEqual((100.0, "no_value"), (record["no_value"], record["status"]))
        # (C) 1 to 29 people with no value give no share.
        record = dr.summary("literacy", [1] * 60 + [None] * 10 + [None] * 10, drafts)
        self.assertIsNone(record["no_value"])
        self.assertTrue(record["no_value_small"])

    def test_the_mean_of_a_number(self):
        hours = [40.0] * 30 + [20.0] * 10
        drafts = drafts_of(weight=[1.0] * 40, lstatus=[1] * 40)
        record = dr.summary("whours", hours, drafts)
        self.assertEqual(("number", 35.0), (record["kind"], record["mean"]))
        self.assertEqual("the people with lstatus 1", record["universe"])
        # (C) Fewer than 30 people with a value give no mean.
        record = dr.summary("whours", [40.0] * 29 + [None] * 11, drafts)
        self.assertNotIn("mean", record)
        self.assertEqual("small", record["status"])

    def test_no_draft_holds_a_respondent_value(self):
        # Invented markers of one person each: an age, a text of a code
        # variable, a number of a number variable, a raw weight and a
        # household id.
        ages = [30] * 59 + [117]
        urban = [1] * 30 + [0] * 29 + ["QXZ-unique-text"]
        hours = [40.0] * 59 + [987.654]
        raw = [2.0] * 59 + [4321.987]
        hhid = [f"house-{index:03d}" for index in range(60)]
        drafts = drafts_of(weight=[1.0] * 60, age=ages, lstatus=[1] * 60)
        records = [dr.summary("urban", urban, drafts), dr.summary("whours", hours, drafts),
                   dr.summary("hhid", hhid, drafts), dr.summary("age", ages, drafts),
                   dr.summary("weight_q", raw, drafts)]
        text = json.dumps(records)
        # (C) No marker of one person is in the records.
        for marker in ("117", "QXZ", "987.654", "4321.987", "house-"):
            self.assertNotIn(marker, text)
        # (W) The records hold the counts, the shares and the means.
        self.assertEqual([(1, 30, 50.0)], [(row["code"], row["count"], row["share"])
                                          for row in records[0]["codes"]])
        # The text outside the codes and code 0 are hidden together (30
        # people), so no row names the text.
        self.assertEqual({"codes": 2, "count": 30, "share": 50.0}, records[0]["hidden"])
        self.assertEqual((55.79, 31.45, 74.0), (records[1]["mean"], records[3]["mean"],
                                                records[4]["mean"]))
        self.assertEqual(60, records[2]["distinct"])

    def test_no_ilostat_part_holds_the_count_of_a_small_group(self):
        # Invented: 1,000 employed people and 1,000 people outside the labor
        # force, each of weight 1,000, and a group of unemployed people, each
        # of weight 777. The invented ILOSTAT counts equal ours.
        def found_for(people):
            rows = 2000 + people
            lstatus = [1] * 1000 + [3] * 1000 + [2] * people
            drafts = drafts_of(weight=[1000.0] * 2000 + [777.0] * people,
                               age=[30] * rows, minlaborage=[15] * rows, lstatus=lstatus)
            unemployed = 777 * people
            return part("lstatus", lstatus, drafts, lstatus_cache(
                2024, employed=1_000_000, unemployed=unemployed,
                labor_force=1_000_000 + unemployed, population=2_000_000 + unemployed))

        def rate(rows):
            return next(row for row in rows if row["key"] == "unemployment_rate")

        for people in (1, 29):
            with self.subTest(people=people):
                found = found_for(people)
                counts = found["counts"]
                # (C) A row of fewer than 30 people blanks every count and the
                # total. So the total less the shown rows gives no weight.
                self.assertTrue(counts["counts_small"])
                self.assertIsNone(counts["total"]["ours"])
                self.assertEqual([None, None, None],
                                 [row["ours"] for row in counts["rows"]])
                # (C) The unemployment rate of the small group has no share.
                share = rate(counts["shares"])
                self.assertEqual((None, True), (share["ours"], share.get("small")))
                group = rate(found["groups"][0]["rows"])
                self.assertEqual((None, None, True),
                                 (group["ours"], group["gap"], group.get("small")))
        # (W) With 30 unemployed people, the counts, the total and the rate stay.
        found = found_for(30)
        counts = found["counts"]
        self.assertNotIn("counts_small", counts)
        self.assertEqual(2_023_310, counts["total"]["ours"])
        self.assertEqual([1_000_000, 23_310, 1_000_000],
                         [row["ours"] for row in counts["rows"]])
        share = rate(counts["shares"])
        self.assertEqual((2.3, None), (share["ours"], share.get("small")))
        self.assertEqual(2.3, rate(found["groups"][0]["rows"])["ours"])
        # (W) The 2,000-person fixture keeps its counts and its rate.
        found = part("lstatus", LSTATUS, lstatus_drafts(), lstatus_cache(
            2024, employed=900_000, unemployed=100_000, labor_force=1_000_000,
            population=2_000_000))
        counts = found["counts"]
        self.assertNotIn("counts_small", counts)
        self.assertEqual(2_000_000, counts["total"]["ours"])
        self.assertEqual([900_000, 100_000, 1_000_000],
                         [row["ours"] for row in counts["rows"]])
        self.assertEqual(10.0, rate(counts["shares"])["ours"])

    def test_the_universe_needs_its_parent(self):
        record = dr.summary("empstat", [1] * 40, drafts_of(weight=[1.0] * 40))
        # (C) With no lstatus the universe is every person, and it says why.
        self.assertEqual("every person, because lstatus has no draft and no approval",
                         record["universe"])


class TheTotalCheckTests(unittest.TestCase):
    """Step 1 of the owner's procedure: our people aged 15+ against the
    ILOSTAT population aged 15+ of the same year."""

    def test_equal_and_unequal_totals(self):
        drafts = lstatus_drafts()
        # (W) Ours is 2,000,000 people aged 15+ (the 20 children aged 10
        # are out). ILOSTAT 2,001,000 is within 0.1%: equal.
        cache = lstatus_cache(2024, employed=900_000, unemployed=100_000,
                              labor_force=1_000_000, population=2_001_000)
        check = dr.total_check(drafts, cache, 2024)
        self.assertEqual(("equal", 2_000_000, 2_001_000, -1_000, True),
                         (check["status"], check["ours"], check["ilostat"],
                          check["gap"], check["same"]))
        self.assertEqual("POP_XWAP_SEX_AGE_NB_A", check["id"])
        # (C) ILOSTAT 2,100,000 is 4.76% away: different.
        cache = lstatus_cache(2024, employed=900_000, unemployed=100_000,
                              labor_force=1_000_000, population=2_100_000)
        check = dr.total_check(drafts, cache, 2024)
        self.assertEqual(("different", -100_000, -4.76, False),
                         (check["status"], check["gap"], check["percent"], check["same"]))

    def test_the_total_uses_age_and_weight_only(self):
        # (W) The lstatus of 1,500 people is blank; the total still counts
        # them, because it uses the age and the weight only.
        lstatus = [None] * 1500 + [1] * 500 + [None] * 20
        drafts = drafts_of(weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE, lstatus=lstatus)
        cache = lstatus_cache(2024, employed=900_000, unemployed=100_000,
                              labor_force=1_000_000, population=2_000_000)
        self.assertEqual("equal", dr.total_check(drafts, cache, 2024)["status"])

    def test_the_total_check_of_each_ilostat_year_and_its_gaps(self):
        drafts = lstatus_drafts()
        cache = lstatus_cache(2023, employed=915_000, unemployed=85_000,
                              labor_force=1_000_000, population=2_000_000)
        found = part("lstatus", LSTATUS, drafts, cache)
        checks = dr.total_checks(found, drafts, cache, 2024)
        self.assertEqual([(2023, "equal")], [(item["year"], item["status"])
                                            for item in checks])
        record = {"variable": "lstatus", "ilostat": found, "totals": checks,
                  "summary": {"status": "ok"}}
        trigger = dr.triggers("lstatus", record, year=2024)
        # (W) The trigger holds its rows and the total check for the second look.
        self.assertEqual([dr.ILOSTAT_GAP], [item["kind"] for item in trigger])
        self.assertEqual(checks, trigger[0]["totals"])

    def test_no_weight_no_age_and_no_population(self):
        cache = lstatus_cache(2024, employed=1, unemployed=1, labor_force=2,
                              population=2_000_000)
        self.assertEqual("no_weight", dr.total_check(drafts_of(age=AGE), cache,
                                                     2024)["status"])
        self.assertEqual("no_age", dr.total_check(drafts_of(weight=WEIGHT), cache,
                                                  2024)["status"])
        self.assertEqual("no_population", dr.total_check(
            drafts_of(weight=WEIGHT, age=AGE), cache, 2022)["status"])
        # The population reader reads the stored series and no WDI figure.
        self.assertEqual({"year": 2024, "people": 2_000_000, "id": "POP_XWAP_SEX_AGE_NB_A",
                          "data_source": SOURCE}, shortlist.population_15(cache, 2024))
        self.assertIsNone(shortlist.population_15({"year": 2024}, 2024))

    def test_the_fetch_stores_the_population_aged_15_and_older(self):
        import test_benchmark_counts  # noqa: PLC0415 - the fetch of the GEO fixtures

        # (W) The fetch of the stored series (the public GEO 2024 answers of
        # the fixtures, read with no network) keeps POP_XWAP_SEX_AGE_NB_A for
        # the year, so the total check needs no new request.
        found = shortlist.population_15(test_benchmark_counts.fixture_cache(), 2024)
        self.assertEqual((2024, 2_975_247, "POP_XWAP_SEX_AGE_NB_A"),
                         (found["year"], found["people"], found["id"]))


def geo_cache() -> dict:
    """benchmarks.json of the public GEO 2024 fixtures, read with no network."""
    import test_benchmark_counts  # noqa: PLC0415 - the fetch of the GEO fixtures

    return test_benchmark_counts.fixture_cache()


def ints_of(item) -> list:
    """Every whole number of a record, in no order (no True and no False)."""
    if isinstance(item, bool):
        return []
    if isinstance(item, int):
        return [item]
    if isinstance(item, dict):
        return [number for value in item.values() for number in ints_of(value)]
    if isinstance(item, (list, tuple)):
        return [number for value in item for number in ints_of(value)]
    return []


def derivable(record, weight) -> bool:
    """True when the record holds ``weight`` as a number, or as the gap of
    two of its numbers."""
    numbers = set(ints_of(record))
    return weight in numbers or any(number + weight in numbers for number in numbers)


def blank_lstatus(people, *, weight=777.0, rows_of=(1000, 100, 1000)):
    """(drafts, lstatus) of an invented lstatus: 1,000 employed, 100
    unemployed and 1,000 outside the labor force, each aged 30 with weight
    1,000, and ``people`` people aged 30 with ``weight`` and no lstatus."""
    employed, unemployed, outside = rows_of
    valued = employed + unemployed + outside
    rows = valued + people
    lstatus = [1] * employed + [2] * unemployed + [3] * outside + [None] * people
    drafts = drafts_of(weight=[1000.0] * valued + [weight] * people, age=[30] * rows,
                       minlaborage=[15] * rows, lstatus=lstatus)
    return drafts, lstatus


def numbers_of(drafts, variable, column, cache) -> dict:
    """The record of one variable with its numbers (add_numbers), in the store."""
    record = {"variable": variable}
    drafts.results[variable] = record
    dr.add_numbers(record, variable, column, drafts, year=2024, cache=cache)
    return record


class TheSmallGroupGuardTests(unittest.TestCase):
    """No total of the drafts gives the weight of 1 to 29 people, and a gap
    row of a hidden figure still starts the trigger (fix round 2)."""

    # The invented ILOSTAT: the counts of the fixture, and a population aged
    # 15+ of 2,101,000 (no gap of two numbers is the weight of the group).
    CACHE = dict(employed=1_000_000, unemployed=100_000, labor_force=1_100_000,
                 population=2_101_000)

    def test_1_and_29_people_with_no_lstatus_give_no_derivable_figure(self):
        cache = lstatus_cache(2024, **self.CACHE)
        for people in (1, 29):
            with self.subTest(people=people):
                drafts, lstatus = blank_lstatus(people)
                record = numbers_of(drafts, "lstatus", lstatus, cache)
                drafts.guard_totals()
                check = record["totals"][0]
                # (C) The check keeps its status and no figure of ours.
                self.assertIn(check["status"], {"equal", "different"})
                self.assertEqual((None, True, dr.WORDS["total_hidden"]),
                                 (check["ours"], check["hidden"], check["reason"]))
                self.assertNotIn("gap", check)
                self.assertNotIn("percent", check)
                # (C) No number of the record and no gap of two numbers is
                # the summed weight of the group.
                self.assertFalse(derivable(record, 777 * people))
                # (W) The summary keeps its codes and its total.
                self.assertEqual(2_100_000, record["summary"]["total"])
        # (W) 30 people keep the numbers: the gap is the weight of 30 people.
        drafts, lstatus = blank_lstatus(30)
        record = numbers_of(drafts, "lstatus", lstatus, cache)
        drafts.guard_totals()
        check = record["totals"][0]
        self.assertEqual((2_123_310, 22_310, "different"),
                         (check["ours"], check["gap"], check["status"]))
        self.assertNotIn("hidden", check)
        self.assertEqual(23_310, check["ours"] - record["summary"]["total"])

    def test_the_2000_person_fixture_keeps_every_number(self):
        # (W) No count of the fixture differs from another by 1 to 29
        # people: the 20 children aged 10 are outside every universe.
        drafts = lstatus_drafts()
        record = numbers_of(drafts, "lstatus", LSTATUS, lstatus_cache(
            2024, employed=900_000, unemployed=100_000, labor_force=1_000_000,
            population=2_001_000))
        drafts.guard_totals()
        self.assertEqual(("equal", 2_000_000, -1_000), (record["totals"][0]["status"],
                                                        record["totals"][0]["ours"],
                                                        record["totals"][0]["gap"]))
        self.assertEqual(2_000_000, record["ilostat"]["counts"]["total"]["ours"])
        self.assertEqual([1, 2, 3], [row["code"] for row in record["summary"]["codes"]])

    def test_the_guard_finds_the_derivation_before_it_hides_it(self):
        # (C) Before guard_totals, the record holds no figure of ours either.
        drafts, lstatus = blank_lstatus(1)
        record = numbers_of(drafts, "lstatus", lstatus, lstatus_cache(2024, **self.CACHE))
        self.assertIsNone(record["totals"][0]["ours"])
        # (C) The full check of total_checks gives the weight of the person
        # with the summary total. The guard exists for this.
        full = dr.total_checks(record["ilostat"], drafts, lstatus_cache(2024, **self.CACHE),
                               2024)
        self.assertEqual(777, full[0]["ours"] - record["summary"]["total"])

    def test_the_check_of_another_variable_hides_the_same_count(self):
        # The invented empstat of the 1,000 employed: 600 paid employees and
        # 400 self-employed. The GEO fixtures give the ILOSTAT rows.
        cache = geo_cache()
        for people, hidden in ((1, True), (29, True), (30, False)):
            with self.subTest(people=people):
                drafts, lstatus = blank_lstatus(people)
                empstat = [1] * 600 + [4] * 400 + [None] * (1100 + people)
                other = numbers_of(drafts, "empstat", empstat, cache)
                drafts.guard_totals()
                # (W) Alone, the empstat record keeps our count: its own
                # totals differ from it by 1,100 people or more.
                self.assertIsInstance(other["totals"][0]["ours"], int)
                record = numbers_of(drafts, "lstatus", lstatus, cache)
                drafts.guard_totals()
                # (C) With the lstatus record in the store, both checks hide
                # the count for 1 to 29 people with no lstatus. (W) 30
                # people keep it.
                for item in (record, other):
                    self.assertEqual(hidden, item["totals"][0]["ours"] is None,
                                     item["variable"])
                self.assertEqual(not hidden, derivable([record, other], 777 * people))

    def test_a_code_outside_the_table_is_a_small_group_too(self):
        # Invented: the fixture with 40 people with no lstatus (a blank row
        # of 40) and a group with the code 9, outside the GLD codes, each of
        # weight 555. The summary hides code 9 with code 2, and the table
        # has a row for code 2, so the two counts differ by the group. The
        # invented ILOSTAT counts differ from ours, so that no ILOSTAT count
        # meets a count of ours by chance. ILOSTAT gives 98,000 unemployed,
        # so the table total is the same and the unemployed are 2.0% above.
        cache = lstatus_cache(2024, employed=1_000_300, unemployed=98_000,
                              labor_force=1_098_300, population=2_100_500)
        for people in (5, 29, 30):
            with self.subTest(people=people):
                rows = 2100 + 40 + people
                lstatus = [1] * 1000 + [2] * 100 + [3] * 1000 + [None] * 40 + [9] * people
                drafts = drafts_of(weight=[1000.0] * 2140 + [555.0] * people,
                                   age=[30] * rows, minlaborage=[15] * rows, lstatus=lstatus)
                record = numbers_of(drafts, "lstatus", lstatus, cache)
                drafts.guard_totals()
                counts = record["ilostat"]["counts"]
                self.assertEqual(["unemployed"], count_keys(record["ilostat"]))
                gap = next(row for row in record["ilostat"]["gaps"] if row["kind"] == "count")
                if people < 30:
                    self.assertEqual({"codes": 2, "count": 100_000 + 555 * people,
                                      "share": record["summary"]["hidden"]["share"]},
                                     record["summary"]["hidden"])
                    # (C) The table keeps no count, and no number of the
                    # record or gap of two numbers is the weight of the group.
                    self.assertTrue(counts["counts_small"])
                    self.assertEqual([None, None, None, None, None],
                                     [*(row["ours"] for row in counts["rows"]),
                                      counts["total"]["ours"], counts["blank"]["ours"]])
                    self.assertFalse(derivable(record, 555 * people))
                    # (C) The count gap of the unemployed starts the trigger
                    # with no figure of ours.
                    self.assertEqual(("count", "unemployed", None, None, True, dr.ABOVE),
                                     (gap["kind"], gap["key"], gap["ours"], gap["percent"],
                                      gap["hidden"], gap["direction"]))
                else:
                    # (W) 30 people have their own row in the summary, and the
                    # table, its count gap and the total check keep their counts.
                    self.assertIn(16_650, [row["count"] for row in record["summary"]["codes"]])
                    self.assertNotIn("counts_small", counts)
                    self.assertEqual((2_100_000, 40_000), (counts["total"]["ours"],
                                                           counts["blank"]["ours"]))
                    self.assertEqual(("unemployed", 100_000, 2.0, False),
                                     (gap["key"], gap["ours"], gap["percent"], gap["hidden"]))
                    self.assertIsInstance(record["totals"][0]["ours"], int)

    def test_each_pair_of_counts_finds_the_group_when_children_are_in_the_universe(self):
        # Invented: minlaborage 10, 40 children aged 12 of weight 800 with
        # lstatus ``child``, the 2,100 people aged 30 of the fixture, 40
        # people aged 30 with no lstatus, and a group aged 30 of weight 555
        # with the code 9. The children are in the summary but not in the
        # table (aged 15+), so the two totals differ by 40 people or more.
        cache = lstatus_cache(2024, employed=1_000_300, unemployed=98_000,
                              labor_force=1_098_300, population=2_100_500)

        def record_for(child, people):
            lstatus = ([child] * 40 + [1] * 1000 + [2] * 100 + [3] * 1000 + [None] * 40
                       + [9] * people)
            rows = len(lstatus)
            drafts = drafts_of(weight=[800.0] * 40 + [1000.0] * 2140 + [555.0] * people,
                               age=[12] * 40 + [30] * (rows - 40), minlaborage=[10] * rows,
                               lstatus=lstatus)
            record = numbers_of(drafts, "lstatus", lstatus, cache)
            drafts.guard_totals()
            return record

        # (a) The children are employed. Only the hidden group of codes 2 and
        # 9 of the summary against the row of code 2 of the table gives the
        # weight of the code-9 group.
        record = record_for(1, 5)
        self.assertTrue(record["ilostat"]["counts"]["counts_small"])
        self.assertFalse(derivable(record, 555 * 5))
        self.assertNotIn("counts_small", record_for(1, 30)["ilostat"]["counts"])
        # (b) The children are unemployed. Our count aged 15+ less the table
        # total and the blank row gives the weight of the group, so the total
        # check hides its count, and the table keeps its counts.
        record = record_for(2, 5)
        self.assertNotIn("counts_small", record["ilostat"]["counts"])
        self.assertEqual((None, True), (record["totals"][0]["ours"],
                                        record["totals"][0]["hidden"]))
        self.assertFalse(derivable(record, 555 * 5))
        record = record_for(2, 30)
        self.assertEqual(16_650, record["totals"][0]["ours"]
                         - record["ilostat"]["counts"]["total"]["ours"]
                         - record["ilostat"]["counts"]["blank"]["ours"])

    def test_the_total_check_finds_a_small_group_outside_the_table(self):
        # (C) The summary shows no total (every code hidden), so only the
        # total check can meet the table. Our count less the table total and
        # the blank row is the weight of 5 people with the code 9.
        adults = [True] * 2145
        table = [True] * 2100 + [False] * 45
        drafts = dr.DraftStore(approved_columns.ApprovedColumns())
        record = {"variable": "lstatus", "totals": []}
        drafts.results["lstatus"] = record
        full = [{"year": 2024, "ours": 2_145, "status": "equal", "gap": 0, "percent": 0.0}]
        drafts.hold_numbers("lstatus", [dr._bits(table), dr._bits(table[:2100] + [True] * 40
                                                                 + [False] * 5)],
                            dr._bits(adults), full)
        drafts.guard_totals()
        self.assertEqual((None, "equal"), (record["totals"][0]["ours"],
                                           record["totals"][0]["status"]))
        # (W) With 30 such people the check keeps its count.
        adults = [True] * 2170
        table = [True] * 2100 + [False] * 70
        drafts.hold_numbers("lstatus", [dr._bits(table), dr._bits(table[:2100] + [True] * 40
                                                                 + [False] * 30)],
                            dr._bits(adults), full)
        drafts.guard_totals()
        self.assertEqual(2_145, record["totals"][0]["ours"])

    def test_an_empty_or_small_empstat_code_5_keeps_the_count_trigger(self):
        import test_benchmark_counts as tc  # noqa: PLC0415 - the invented card

        cache = geo_cache()
        for other in (0, 10, 30):
            with self.subTest(other=other):
                values, weights, ages = tc.column([
                    ([1], 40, 24_375.0), ([2], 40, 2_002.5), ([3], 40, 1_125.0),
                    ([4], 40, 18_012.5), ([5], other, 20.0)])
                lstatus = [1] * len(values)
                drafts = drafts_of(weight=weights, age=ages, lstatus=lstatus)
                found = part("empstat", values, drafts, cache)
                card = sc.compute(SimpleNamespace(year=2024, store=tc.Store(
                    weight=weights, age=ages, lstatus=lstatus)), cache, "empstat",
                    lambda: values)
                text = " ".join(line.strip() for line in sc.lines(tc.Screen(), card))
                rows = [row for row in found["gaps"] if row["kind"] == "count"]
                if other < 30:
                    # (C) The table hides its counts, but the count rows start
                    # the trigger, as the limit flag of the card names them.
                    self.assertTrue(found["counts"]["counts_small"])
                    self.assertEqual(["wage", "non_paid", "employer", "self_employed"],
                                     count_keys(found))
                    self.assertIn("paid employee differs by 1.5%, non-paid employee by "
                                  "5.4%, employer by 1.7% and self-employed by 130.5% "
                                  "(limit 1%)", text)
                    # (C) The rows hold no figure of ours.
                    for row in rows:
                        self.assertEqual((None, None, None, True),
                                         (row["ours"], row["gap"], row["percent"],
                                          row["hidden"]))
                        self.assertEqual(dr.WORDS["gap_hidden"], row["reason"])
                    self.assertEqual([dr.ABOVE, dr.BELOW, dr.ABOVE, dr.ABOVE],
                                     [row["direction"] for row in rows])
                    # (C) The share of other (fewer than 30 people) starts the
                    # trigger with no figure, as the card names it.
                    share = next(row for row in found["gaps"] if row["key"] == "other")
                    self.assertEqual((None, None, 23.0, True),
                                     (share["ours"], share["gap"], share["ilostat"],
                                      share["hidden"]))
                    self.assertIn("the share of other by 23.0 points", text)
                else:
                    # (W) With 30 people, the rows keep their figures.
                    self.assertEqual(["wage", "non_paid", "employer", "self_employed",
                                      "other"], count_keys(found))
                    self.assertEqual((975_000, 14_607, 1.5, False),
                                     (rows[0]["ours"], rows[0]["gap"], rows[0]["percent"],
                                      rows[0]["hidden"]))
                    self.assertNotIn("reason", rows[0])
                self.assertEqual(["wage", "self_employed", "other"], rate_keys(found))

    def test_a_small_group_with_no_lstatus_keeps_a_count_only_gap(self):
        import test_benchmark_counts as tc  # noqa: PLC0415 - the screen of the card

        # Invented: the 2,000-person fixture with 0, 5 or 30 more people aged
        # 30 of weight 1,000 and no lstatus. ILOSTAT gives 102,000 unemployed,
        # 2.0% above ours; the rates stay within 0.3 points.
        cache = lstatus_cache(2024, employed=900_000, unemployed=102_000,
                              labor_force=1_002_000, population=2_000_000)
        for people in (0, 5, 30):
            with self.subTest(people=people):
                drafts, lstatus = blank_lstatus(people, weight=1000.0,
                                                rows_of=(900, 100, 1000))
                found = part("lstatus", lstatus, drafts, cache)
                rows = len(lstatus)
                store = tc.Store(weight=[1000.0] * rows, age=[30] * rows,
                                 minlaborage=[15] * rows, lstatus=lstatus)
                card = sc.compute(SimpleNamespace(year=2024, store=store), cache,
                                  "lstatus", lambda: lstatus)
                text = " ".join(line.strip() for line in sc.lines(tc.Screen(), card))
                self.assertIn("! unemployed differs by 2.0% (limit 1%).", text)
                # (C) The count gap starts the trigger for every group size.
                self.assertEqual([("count", "unemployed")],
                                 [(row["kind"], row["key"]) for row in found["gaps"]])
                row = found["gaps"][0]
                self.assertEqual((102_000, dr.BELOW), (row["ilostat"], row["direction"]))
                if people == 5:
                    # (C) The table hides its counts, so the row holds none.
                    self.assertEqual((None, None, None, True),
                                     (row["ours"], row["gap"], row["percent"],
                                      row["hidden"]))
                else:
                    # (W) 0 or 30 people: the row keeps its figures.
                    self.assertEqual((100_000, -2_000, -2.0, False),
                                     (row["ours"], row["gap"], row["percent"],
                                      row["hidden"]))


class TheTriggerTests(unittest.TestCase):
    """The triggers of code and the skips of the design."""

    def test_no_proposal_and_no_value(self):
        self.assertEqual([dr.NO_PROPOSAL], [item["kind"] for item in dr.triggers(
            "male", {"no_proposal": True, "reason": "the fill gave no proposal"},
            year=2024)])
        self.assertEqual([dr.NO_VALUE], [item["kind"] for item in dr.triggers(
            "literacy", {"summary": {"status": "no_value", "universe": "u"}}, year=2024)])
        # (W) A result with values starts nothing.
        self.assertEqual([], dr.triggers("literacy", {"summary": {"status": "ok"}},
                                         year=2024))

    def test_the_skips_start_nothing(self):
        for skip in ("code_built", "code_derived", "data_minimum", "note", "person",
                     "second_look", "stopped"):
            with self.subTest(skip=skip):
                self.assertEqual([], dr.triggers("male", {"no_proposal": True,
                                                          "skip": skip}, year=2024))
        self.assertEqual([], dr.triggers("male", {"no_proposal": True, "decided": True},
                                         year=2024))
        self.assertEqual("code_built", dr._skip_reason("hhid", "code_built", {}, ()))
        self.assertEqual("code_built", dr._skip_reason("pid", "keys_unclear", None, ()))
        self.assertEqual("note", dr._skip_reason("male", None, {}, ("male",)))
        self.assertEqual("code_counted", dr._skip_reason("hsize", None, None, ()))
        self.assertEqual("data_minimum", dr._skip_reason(
            "minlaborage", None, {"construction": {"operation": "data_minimum"}}, ()))
        # (W) A model proposal is no skip.
        self.assertIsNone(dr._skip_reason("male", None, {"construction": {}}, ()))


class TheBindingTests(unittest.TestCase):
    """A draft parent is bound for the execution only."""

    def proposal(self, pins):
        return {"variable": "whours", "dependencies": sorted(pins),
                "dependency_revisions": dict(pins)}

    def bind(self, proposal, approved=None, drafts=None):
        return proposal_runtime.bind_draft_dependencies(
            proposal, approved_dependencies=approved or {},
            draft_revisions=drafts or {}, expected_survey_id="TST_2024_LFS",
            expected_input_revision=REVISION)

    def test_a_draft_pin_takes_the_draft_and_the_saved_copy_keeps_its_pin(self):
        draft = proposal_transport.DRAFT_DEPENDENCY_REVISION
        proposal = self.proposal({"lstatus": draft})
        held = copy.deepcopy(proposal)
        bound = self.bind(proposal, drafts={"lstatus": "f" * 64})
        self.assertEqual({"lstatus": "f" * 64}, bound["dependency_revisions"])
        # (W) The proposal keeps its DRAFT pin; the bound copy is new.
        self.assertEqual(held, proposal)
        # (W) An approval wins over a draft.
        bound = self.bind(proposal, approved={"lstatus": identity("d" * 64)},
                          drafts={"lstatus": "f" * 64})
        self.assertEqual({"lstatus": "d" * 64}, bound["dependency_revisions"])

    def test_the_refusals(self):
        draft = proposal_transport.DRAFT_DEPENDENCY_REVISION
        # (C) No approval and no draft.
        with self.assertRaises(proposal_runtime.ProposalRuntimeError):
            self.bind(self.proposal({"lstatus": draft}))
        # (C) A real pin on a parent with a draft only.
        with self.assertRaises(proposal_runtime.ProposalRuntimeError):
            self.bind(self.proposal({"lstatus": "d" * 64}), drafts={"lstatus": "f" * 64})
        # (C) A real pin that differs from the approval.
        with self.assertRaises(proposal_runtime.ProposalRuntimeError):
            self.bind(self.proposal({"lstatus": "a" * 64}),
                      approved={"lstatus": identity("d" * 64)})
        # (C) A draft revision that is not a fingerprint.
        with self.assertRaises(proposal_runtime.ProposalRuntimeError):
            self.bind(self.proposal({"lstatus": draft}), drafts={"lstatus": "x"})


class TheDraftStoreTests(unittest.TestCase):
    def test_an_approval_wins_and_the_rows_must_agree(self):
        approved = approved_columns.ApprovedColumns()
        approved.add("age", [30] * 3, identity("d" * 64))
        drafts = drafts_of(approved, age=[1] * 3, weight=[1.0] * 3)
        self.assertEqual(([30] * 3, dr.APPROVED, "d" * 64),
                         (drafts.column("age"), drafts.source("age"), drafts.revision("age")))
        self.assertEqual((dr.DRAFT, ("weight",)), (drafts.source("weight"),
                                                    drafts.draft_names()))
        # (C) A draft with another row count is refused.
        with self.assertRaises(dr.DraftError):
            drafts.add("male", "a1", [1] * 4, "e" * 64)
        # The inputs of lstatus: the approved age and the draft minlaborage.
        drafts.add("minlaborage", "a2", [15] * 3, "f" * 64)
        chosen = drafts.inputs_for("lstatus", {"dependencies": []})
        self.assertEqual({"age": "d" * 64, "minlaborage": "f" * 64}, chosen.pins)


class TheRunTests(rf.RunCase):
    """The step after each fill in the run of the invented survey."""

    def files(self) -> dict:
        found = {}
        for folder, _dirs, names in os.walk(self.work):
            for name in names:
                path = Path(folder) / name
                found[str(path)] = path.read_bytes()
        return found

    def run_all(self, wrapper):
        script = rf.RunScript()
        ask, lines, held = self.answers(*rf.card_answers(script))
        with mock.patch.object(section_run, "draft_step", wrapper), \
                mock.patch.object(section_session.readiness_chat, "build_runner",
                                  side_effect=script.factory):
            code = survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=script.factory)
        return code, lines, held

    def test_the_drafts_after_each_fill_with_draft_parents_and_no_write(self):
        real = section_run.draft_step
        seen: list = []

        sources: dict = {}

        def wrapper(*args, **kwargs):
            before = self.files()
            ok = real(*args, **kwargs)
            # (C) The step writes no file and changes none.
            self.assertEqual(before, self.files())
            drafts = kwargs["state"].drafts
            sources[args[2]] = {name: drafts.source(name)
                                for name in ("age", "minlaborage", "lstatus")}
            seen.append((args[2], ok, kwargs["state"]))
            return ok

        code, lines, held = self.run_all(wrapper)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        # (W) One step after each fill: DEM, GEO and LS fill on this fixture.
        self.assertEqual([("DEM", True), ("GEO", True), ("LS", True)],
                         [(section, ok) for section, ok, _state in seen])
        results = seen[-1][2].drafts.results
        # (W) After the LS fill, before any card, lstatus runs with the draft
        # age of DEM and the draft minlaborage of LS, and its universe is the
        # labor universe.
        self.assertEqual(dr.DRAFT, results["lstatus"]["status"])
        self.assertEqual({"age": dr.DRAFT, "minlaborage": dr.DRAFT, "lstatus": dr.DRAFT},
                         sources["LS"])
        self.assertEqual({"age": dr.DRAFT, "minlaborage": None, "lstatus": None},
                         sources["DEM"])
        self.assertIn("minlaborage", results["lstatus"]["summary"]["universe"])
        # (C) The fixture has 4 rows: no draft gives a count or a share.
        for name, record in results.items():
            numbers = record.get("summary") or {}
            self.assertNotIn("codes", numbers, name)
            self.assertNotIn("mean", numbers, name)
        # (C) A no-source variable of the fill starts the trigger "no proposal".
        self.assertEqual([dr.NO_PROPOSAL], [item["kind"]
                                            for item in results["male"]["triggers"]])
        # (W) A variable that code counts starts nothing.
        self.assertEqual([], results["hsize"]["triggers"])
        # (W) The run shows no line for the drafts.
        self.assertFalse(any("draft" in line.lower() for line in lines))

    def test_each_draft_step_gives_the_total_checks_their_numbers(self):
        real = dr.DraftStore.guard_totals
        calls: list = []

        def spy(store):
            calls.append(store)
            return real(store)

        with mock.patch.object(dr.DraftStore, "guard_totals", spy):
            code, lines, held = self.run_all(section_run.draft_step)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        # (C) The draft step of each fill (DEM, GEO and LS) reads every
        # record of the store before it ends.
        self.assertEqual(3, len(calls))

    def test_a_fault_in_the_draft_step_does_not_stop_the_run(self):
        real = section_run.draft_step
        states: list = []

        def wrapper(*args, **kwargs):
            states.append(kwargs["state"])
            with mock.patch.object(dr, "compute_agent",
                                   side_effect=RuntimeError("invented fault")):
                return real(*args, **kwargs)

        code, lines, held = self.run_all(wrapper)
        # (W) The run goes on to every card and ends as before.
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertIn("lstatus approved", "\n".join(lines))
        # (C) One dim line for each agent, and no draft for it.
        for section in ("DEM", "GEO", "LS"):
            self.assertEqual(1, [line.strip() for line in lines].count(
                dr.FAULT_LINE.format(agent=section)), section)
        self.assertEqual({}, states[-1].drafts.results)
        self.assertEqual((), states[-1].drafts.draft_names())


if __name__ == "__main__":
    unittest.main()
