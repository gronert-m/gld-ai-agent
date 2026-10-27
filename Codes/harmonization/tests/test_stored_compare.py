"""Tests of the stored comparison of a card and of the token question
(stored_compare.py, and its use in section_run, card_conversation and
benchmark_compare).

Added (2026-10-04, code compare). Owner, 2026-10-04: "so it shoudl shortlist
the relevant indicators already in our series rather than looking up the
entire series... and its just code i dont understand why its using
reasoning? its just code you can run", then "yes, do that shortlist, include
occupation... but sometimes we will ask for variables outside the series, we
need to ask that first, say, the information requested ins not part of the
stored series, do you want to use tokens to read? it would be 30,000 tokens
(say that)... do a mock up". He approved the mockup with "yes".

Every survey, person, code, weight, age, share and published value in here
is invented. Each ours is also worked out by hand in the comments. Every web
answer comes from a fake opener, and the module refuses a network socket, so
no test touches the network. No model call happens: the runners are
scripted, and a runner that must not be built raises. (C) marks a test that a
check stops a fault, (W) a test that correct work gets through.

CHANGED (2026-10-08, no word triggers). Owner, 2026-10-08: "Agree let th
emodel judge by meaning not word rules. please no word triggers...". [s]
no longer reads the words of a message before it sends it: the stored
comparison check (covers) and the token question left talk(). The token
question now comes at the first comparison tool that the agent calls in a
message (stored_compare.call_question). The tests of TheConversationTests
say what they asserted before. covers, gate and the note of
benchmark_compare.compare_card (a direct call) did not change.
"""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_compare  # noqa: E402
import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import card_conversation  # noqa: E402
import harmonize  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import section_session  # noqa: E402
import shortlist  # noqa: E402
import stored_compare as sc  # noqa: E402
import test_compare_requests as compare_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a stored comparison test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def no_web(url):
    raise AssertionError(f"a web call was made: {url}")


def no_runner(*_args, **_kwargs):
    raise AssertionError("a model runner was built")


class Store:
    """The approved columns of a run, and the column of the card that the
    run executed in this pass (held)."""

    def __init__(self, held=None, **columns):
        self.columns = columns
        self._held = held

    def __contains__(self, name):
        return name in self.columns

    def column(self, name):
        return self.columns.get(name)

    def held(self, _root, _variable):
        return self._held


def block(year=2024, **series):
    """A cache with the block of stored series. Each keyword is a series key
    with spaces as "__" ("WDI__SP.URB.TOTL.IN.ZS") and the value (status,
    year, {measure: value})."""
    found = {}
    for name, (status, used, values) in series.items():
        found[name.replace("__", " ")] = {
            "status": status, "year": used,
            "rows": {measure: (None if value is None else {"value": value, "year": used})
                     for measure, value in values.items()}}
    return {"year": year, "sources": {}, shortlist.BLOCK: {"series": found, "urls": []}}


def context(folder, store, year=2024):
    return bt.register(bt.RunContext(survey=Path(folder), folder=Path(folder),
                                     country="TST", year=year, lookups=True,
                                     opener=no_web, store=store))


def rows_of(record):
    """{(source, year, measure): (ours, published, gap)} of a stored record."""
    return {(group["source"], group["year"], row["key"]): (row["ours"], row["published"],
                                                         row["gap"])
            for group in record["groups"] for row in group["rows"]}


# ---------------------------------------------------------------------------
# the pairing of each variable, ours by hand
# ---------------------------------------------------------------------------

# lstatus: 30 employed (weight 2), 6 unemployed and 10 out of the labour force
# (weight 1), aged 30, and 4 people aged 14 coded 2 with weight 3.
LSTATUS = [1] * 30 + [2] * 6 + [3] * 10 + [2] * 4
LS_WEIGHT = [2.0] * 30 + [1.0] * 16 + [3.0] * 4
LS_AGE = [30] * 46 + [14] * 4
# educat7: every code, aged 30, weight 1: 6 of code 1, 4 of code 2, 6 of code
# 3, 4 of code 4, 6 of code 5, 4 of code 6 and 10 of code 7, and 3 blank; and
# 5 people aged 20 with code 7 and weight 5. Each code is in the data, so a
# code at the edge of a pairing (2 or 4) that goes into it changes ours.
EDUCAT7 = ([1] * 6 + [2] * 4 + [3] * 6 + [4] * 4 + [5] * 6 + [6] * 4 + [7] * 10
           + [None] * 3 + [7] * 5)
EDU_WEIGHT = [1.0] * 43 + [5.0] * 5
EDU_AGE = [30] * 43 + [20] * 5
# industrycat10: every code, aged 30, weight 1: 8 in agriculture (1), 3 in
# each of codes 2 to 5, 4 in each of codes 6 to 10, and 10 blank (not
# employed); and one person aged 12 in agriculture with weight 10.
INDUSTRY = ([1] * 8 + [2] * 3 + [3] * 3 + [4] * 3 + [5] * 3 + [6] * 4 + [7] * 4
            + [8] * 4 + [9] * 4 + [10] * 4 + [None] * 10 + [1])
IND_WEIGHT = [1.0] * 50 + [10.0]
IND_AGE = [30] * 50 + [12]
# occup: 4 managers, 8 professionals, 12 service workers, 12 elementary
# occupations, 2 armed forces (10) and 2 other (99), aged 30, weight 1.
OCCUP = [1] * 4 + [2] * 8 + [5] * 12 + [9] * 12 + [10] * 2 + [99] * 2
# empstat: every code, aged 30, weight 1: 18 paid employees (1), 2 non-paid
# employees (2), 2 employers (3), 14 self-employed (4) and 4 other (5); and 5
# paid employees aged 12 with weight 4.
EMPSTAT = [1] * 18 + [2] * 2 + [3] * 2 + [4] * 14 + [5] * 4 + [1] * 5
EMP_WEIGHT = [1.0] * 40 + [4.0] * 5
EMP_AGE = [30] * 40 + [12] * 5
# urban: 26 urban (weight 2) and 14 rural (weight 1), any age.
URBAN = [1] * 26 + [0] * 14
URBAN_WEIGHT = [2.0] * 26 + [1.0] * 14
# male: 22 women and 18 men, weight 1.
MALE = [0] * 22 + [1] * 18


class TheOursTests(unittest.TestCase):
    """Each pairing of the brief, item 1: ours by hand on invented data."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        bt.clear()
        self.addCleanup(bt.clear)

    def compute(self, variable, column, cache, *, year=2024, **store):
        found = context(self._tmp.name, Store(**store), year=year)
        return sc.compute(found, cache, variable, lambda: list(column))

    def test_lstatus(self):
        record = self.compute("lstatus", LSTATUS, block(**{
            "WDI__SL.UEM.TOTL.ZS": ("found", 2024, {"unemployment_rate": 8.0}),
            "WDI__SL.EMP.TOTL.SP.ZS": ("found", 2024, {"employment_to_population": 80.0}),
            "ILOSTAT__UNE_DEAP_SEX_AGE_RT_A": ("found", 2023, {"unemployment_rate": 10.0}),
            "ILOSTAT__EMP_DWAP_SEX_AGE_RT_A": ("found", 2023,
                                               {"employment_to_population": 77.0}),
            "ILOSTAT__EAP_DWAP_SEX_AGE_RT_A": ("found", 2023,
                                               {"labor_force_participation": 85.0})}),
            weight=LS_WEIGHT, age=LS_AGE)
        found = rows_of(record)
        # By hand, aged 15+: employed 30 x 2 = 60, unemployed 6, out 10.
        # Unemployment 6 / 66 = 9.1; employment to population 60 / 76 = 78.9;
        # participation 66 / 76 = 86.8.
        self.assertEqual((9.1, 8.0, 1.1), found[("WDI", 2024, "unemployment_rate")])
        self.assertEqual((78.9, 80.0, -1.1),
                         found[("WDI", 2024, "employment_to_population")])
        self.assertEqual((9.1, 10.0, -0.9), found[("ILOSTAT", 2023, "unemployment_rate")])
        self.assertEqual((86.8, 85.0, 1.8),
                         found[("ILOSTAT", 2023, "labor_force_participation")])
        # (C) The 4 people aged 14 do not count: with them the unemployment
        # rate would be 18 / 78 = 23.1.
        self.assertNotEqual(23.1, found[("WDI", 2024, "unemployment_rate")][0])
        self.assertEqual(["WDI", "ILOSTAT"], [group["source"] for group in record["groups"]])
        self.assertEqual("aged 15+", record["universe"])

    def test_educat7(self):
        record = self.compute("educat7", EDUCAT7, block(**{
            "WDI__SE.PRM.CUAT.ZS": ("found", 2024, {"at_least_3": 70.0}),
            "WDI__SE.SEC.CUAT.UP.ZS": ("found", 2024, {"at_least_5": 45.0}),
            "ILOSTAT__POP_XWAP_SEX_AGE_EDU_NB_A": ("found", 2024,
                                                   {"at_least_3": 74.0,
                                                    "at_least_5": 52.0})}),
            weight=EDU_WEIGHT, age=EDU_AGE)
        found = rows_of(record)
        # By hand, aged 25+ with a code: 40 people. >= 3 (codes 3 to 7): 30 / 40
        # = 75.0. >= 5 (codes 5 to 7): 20 / 40 = 50.0. The 3 blank people are
        # not in the among.
        self.assertEqual((75.0, 70.0, 5.0), found[("WDI", 2024, "at_least_3")])
        self.assertEqual((50.0, 45.0, 5.0), found[("WDI", 2024, "at_least_5")])
        self.assertEqual((50.0, 52.0, -2.0), found[("ILOSTAT", 2024, "at_least_5")])
        # (C) Code 2 is not primary complete: with it >= 3 would be 34 / 40 =
        # 85.0. Code 4 is not secondary complete: with it >= 5 would be 24 /
        # 40 = 60.0.
        self.assertNotEqual(85.0, found[("WDI", 2024, "at_least_3")][0])
        self.assertNotEqual(60.0, found[("WDI", 2024, "at_least_5")][0])
        # (C) The 5 people aged 20 (code 7, weight 5) do not count: with them
        # >= 3 would be 55 / 65 = 84.6.
        self.assertNotEqual(84.6, found[("WDI", 2024, "at_least_3")][0])

    def test_industrycat10(self):
        record = self.compute("industrycat10", INDUSTRY, block(**{
            "WDI__SL.AGR.EMPL.ZS": ("found", 2024, {"agriculture": 25.0}),
            "WDI__SL.IND.EMPL.ZS": ("found", 2024, {"industry": 25.0}),
            "WDI__SL.SRV.EMPL.ZS": ("found", 2024, {"services": 50.0}),
            "ILOSTAT__EMP_TEMP_SEX_ECO_NB_A": ("found", 2024, {
                "agriculture": 21.0, "industry": 29.0, "services": 50.0})}),
            weight=IND_WEIGHT, age=IND_AGE)
        found = rows_of(record)
        # By hand, the employed aged 15+ with a code: 40. Agriculture 8 / 40
        # = 20.0; industry (codes 2 to 5) 12 / 40 = 30.0; services (6 to 10)
        # 20 / 40 = 50.0.
        self.assertEqual((20.0, 25.0, -5.0), found[("WDI", 2024, "agriculture")])
        self.assertEqual((30.0, 25.0, 5.0), found[("WDI", 2024, "industry")])
        self.assertEqual((50.0, 50.0, 0.0), found[("ILOSTAT", 2024, "services")])
        # (C) Code 5 (construction) is industry: without it industry would be
        # 9 / 40 = 22.5. Code 6 is services: in industry it would be 16 / 40 =
        # 40.0.
        self.assertNotEqual(22.5, found[("WDI", 2024, "industry")][0])
        self.assertNotEqual(40.0, found[("WDI", 2024, "industry")][0])
        # (C) The person aged 12 does not count: with it agriculture would be
        # 18 / 50 = 36.0.
        self.assertNotEqual(36.0, found[("WDI", 2024, "agriculture")][0])

    def test_occup(self):
        values = {f"occup_{code}": None for code in range(1, 11)}
        values.update(occup_1=9.0, occup_2=21.0, occup_10=4.0)
        record = self.compute("occup", OCCUP, block(year=2025, **{
            "ILOSTAT__EMP_TEMP_SEX_OCU_NB_A": ("found", 2024, values)}),
            year=2025, weight=[1.0] * 40, age=[30] * 40)
        found = rows_of(record)
        # By hand, among every code (99 included): 40 people. Managers 4 / 40
        # = 10.0; armed forces (10) 2 / 40 = 5.0; technicians (3) 0.0.
        self.assertEqual((10.0, 9.0, 1.0), found[("ILOSTAT", 2024, "occup_1")])
        self.assertEqual((5.0, 4.0, 1.0), found[("ILOSTAT", 2024, "occup_10")])
        self.assertEqual((0.0, None, None), found[("ILOSTAT", 2024, "occup_3")])
        # (C) 99 (other) stays in the among: without it 10 would be 2 / 38 = 5.3.
        self.assertNotEqual(5.3, found[("ILOSTAT", 2024, "occup_10")][0])
        self.assertEqual(10, len(record["groups"][0]["rows"]))
        self.assertEqual("2024, 1 year before the survey", record["groups"][0]["year_flag"])

    def test_empstat_urban_and_male(self):
        record = self.compute("empstat", EMPSTAT, block(**{
            "WDI__SL.EMP.WORK.ZS": ("found", 2024, {"wage": 40.0})}),
            weight=EMP_WEIGHT, age=EMP_AGE)
        # By hand, aged 15+: 18 paid employees among 40 people with a code =
        # 45.0.
        self.assertEqual((45.0, 40.0, 5.0), rows_of(record)[("WDI", 2024, "wage")])
        # (C) The 5 people aged 12 (weight 4) do not count: with them the share
        # would be 38 / 60 = 63.3. Code 2 is not a paid employee: with it the
        # share would be 20 / 40 = 50.0.
        self.assertNotEqual(63.3, rows_of(record)[("WDI", 2024, "wage")][0])
        self.assertNotEqual(50.0, rows_of(record)[("WDI", 2024, "wage")][0])
        # urban needs no age group, so a store with no approved age works (W).
        record = self.compute("urban", URBAN, block(**{
            "WDI__SP.URB.TOTL.IN.ZS": ("found", 2023, {"urban": 58.0})}),
            weight=URBAN_WEIGHT)
        # By hand: 26 x 2 = 52 urban over 52 + 14 = 66: 78.8.
        self.assertEqual((78.8, 58.0, 20.8), rows_of(record)[("WDI", 2023, "urban")])
        self.assertEqual("all ages", record["universe"])
        record = self.compute("male", MALE, block(**{
            "WDI__SP.POP.TOTL.FE.ZS": ("found", 2024, {"female": 50.5})}),
            weight=[1.0] * 40)
        # By hand: 22 women of 40 = 55.0. (C) The share of men would be 45.0.
        self.assertEqual((55.0, 50.5, 4.5), rows_of(record)[("WDI", 2024, "female")])

    def test_empstat_has_a_row_for_each_status_that_is_published(self):
        # Added (2026-10-08, empstat benchmark). Owner, 2026-10-08: "why
        # ILOStat estimates only showing paid employee, how about
        # self-employed, etc???". The published values are invented; ILOSTAT
        # gives no value for code 5 (no count of ICSE 4 or 6).
        record = self.compute("empstat", EMPSTAT, block(**{
            "WDI__SL.EMP.WORK.ZS": ("found", 2024, {"wage": 40.0}),
            "WDI__SL.FAM.WORK.ZS": ("found", 2024, {"non_paid": 4.0}),
            "WDI__SL.EMP.MPYR.ZS": ("found", 2024, {"employer": 6.0}),
            "ILOSTAT__EMP_TEMP_SEX_STE_NB_A": ("found", 2024, {
                "wage": 44.0, "non_paid": 6.0, "employer": 4.0, "self_employed": 36.0,
                "other": None})}),
            weight=EMP_WEIGHT, age=EMP_AGE)
        found = rows_of(record)
        # (W) By hand, aged 15+ among the 40 people with a code: 18 paid
        # employees 45.0, 2 non-paid 5.0, 2 employers 5.0, 14 self-employed
        # 35.0 and 4 other 10.0.
        ilo = [row["key"] for group in record["groups"] if group["source"] == "ILOSTAT"
               for row in group["rows"]]
        self.assertEqual(["wage", "non_paid", "employer", "self_employed"], ilo)
        self.assertEqual((45.0, 44.0, 1.0), found[("ILOSTAT", 2024, "wage")])
        self.assertEqual((5.0, 6.0, -1.0), found[("ILOSTAT", 2024, "non_paid")])
        self.assertEqual((5.0, 4.0, 1.0), found[("ILOSTAT", 2024, "employer")])
        self.assertEqual((35.0, 36.0, -1.0), found[("ILOSTAT", 2024, "self_employed")])
        # (C) A status that ILOSTAT does not publish shows no row, and no line.
        self.assertNotIn(("ILOSTAT", 2024, "other"), found)
        self.assertEqual([], record["missing"])
        # (W) The WDI rows of the same statuses, in the order of the codes.
        wdi = [row["key"] for group in record["groups"] if group["source"] == "WDI"
               for row in group["rows"]]
        self.assertEqual(["wage", "non_paid", "employer"], wdi)
        self.assertEqual((5.0, 4.0, 1.0), found[("WDI", 2024, "non_paid")])
        self.assertEqual((5.0, 6.0, -1.0), found[("WDI", 2024, "employer")])
        # (C) Code 1 is not code 2: with the non-paid employees the wage share
        # would be 20 / 40 = 50.0.
        self.assertNotEqual(50.0, found[("WDI", 2024, "wage")][0])
        self.assertEqual("aged 15+", record["universe"])

    def test_an_old_benchmarks_json_with_one_empstat_row_still_works(self):
        # Added (2026-10-08, empstat benchmark). A block of before this change:
        # the ILOSTAT entry has the row "wage" only, and the two new WDI
        # series are not in it. The values are invented.
        old = block(**{"WDI__SL.EMP.WORK.ZS": ("found", 2024, {"wage": 40.0}),
                       "ILOSTAT__EMP_TEMP_SEX_STE_NB_A": ("found", 2023, {"wage": 44.0})})
        record = self.compute("empstat", EMPSTAT, old, weight=EMP_WEIGHT, age=EMP_AGE)
        # (W) The card shows the wage row of each source, as before.
        self.assertEqual({("WDI", 2024, "wage"): (45.0, 40.0, 5.0),
                          ("ILOSTAT", 2023, "wage"): (45.0, 44.0, 1.0)}, rows_of(record))
        # A series that the cache does not hold is no value, as for an edit.
        self.assertEqual(["WDI SL.FAM.WORK.ZS: no value within 5 years of 2024",
                          "WDI SL.EMP.MPYR.ZS: no value within 5 years of 2024"],
                         record["missing"])

    def test_no_approved_weight_gives_no_ours_and_one_line(self):
        record = self.compute("urban", URBAN, block(**{
            "WDI__SP.URB.TOTL.IN.ZS": ("found", 2024, {"urban": 58.0})}))
        # (C) No weight: ours is empty, and the record says why.
        self.assertEqual((None, 58.0, None), rows_of(record)[("WDI", 2024, "urban")])
        self.assertIn("weight has no approval", record["ours_note"])
        # (C) Fewer than 30 people: no ours.
        record = self.compute("urban", URBAN[:20], block(**{
            "WDI__SP.URB.TOTL.IN.ZS": ("found", 2024, {"urban": 58.0})}),
            weight=URBAN_WEIGHT[:20])
        self.assertIn("fewer than 30 people", record["ours_note"])


# ---------------------------------------------------------------------------
# the automatic block, the year flag and a missing benchmark
# ---------------------------------------------------------------------------


def screen(lines):
    return plan_page.Screen(say=lines.append)


class TheBlockTests(unittest.TestCase):
    """The block that code computes before the card shows (brief item 3)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name) / "Work" / "harmonization"
        bt.clear()
        self.addCleanup(bt.clear)

    def card(self, variable, column, cache, *, year=2024, **store):
        root = self.folder / "variables" / variable / "attempts" / "a1"
        root.mkdir(parents=True)
        (root / "result.json").write_text(json.dumps({"result_revision": "r1"}),
                                          encoding="utf-8")
        if cache is not None:
            (self.folder / benchmarks.CACHE_NAME).write_text(json.dumps(cache),
                                                             encoding="utf-8")
        context(self.folder, Store(**store), year=year)
        # card_values gives the column of the card; its own tests are in
        # test_compare_requests.TheCardValuesTests.
        patch = mock.patch.object(bt, "card_values",
                                  lambda *_a, **_k: (lambda: list(column)))
        patch.start()
        self.addCleanup(patch.stop)
        return root

    def refresh(self, root):
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=no_runner):
            return sc.refresh(Path(self._tmp.name), None, root, section="OCC",
                              column_loader=None)

    def block_lines(self, root, variable):
        lines: list[str] = []
        proposal_review._compare_block(screen(lines), root, variable)
        # CHANGED (2026-10-26, screen layout): one blank line comes before
        # the rule of each block. The helper checks it and gives the lines
        # from the rule on, so the indexes of the tests do not change.
        if lines:
            self.assertEqual("", lines[0])
            return lines[1:]
        return lines

    def test_the_block_of_the_mockup_with_no_request(self):
        values = {f"occup_{code}": round(code * 1.1, 1) for code in range(1, 11)}
        root = self.card("occup", OCCUP, block(year=2025, **{
            "ILOSTAT__EMP_TEMP_SEX_OCU_NB_A": ("found", 2024, values)}),
            year=2025, weight=[1.0] * 40, age=[30] * 40)
        # (W) Code computes it: no runner is built, and no web call is made.
        self.assertTrue(self.refresh(root))
        lines = self.block_lines(root, "occup")
        label = " " * proposal_review.CARD_LABEL
        self.assertEqual("COMPARE    stored series, computed by code (no tokens)", lines[1])
        self.assertRegex(lines[2], r"^ {11}share of the employed +ours +ILOSTAT 2024 +gap$")
        # Managers: ours 4 / 40 = 10.0, ILOSTAT 1.1, gap 8.9.
        self.assertRegex(lines[3], r"^ {11}1 Managers +10\.0 +1\.1 +8\.9$")
        self.assertRegex(lines[12], r"^ {11}10 Armed forces +5\.0 +11\.0 +-6\.0$")
        self.assertEqual(label + "source  ILOSTAT EMP_TEMP_SEX_OCU_NB_A, ISCO-08 major "
                         "groups", lines[13])
        self.assertEqual(label + "flag 2024, 1 year before the survey", lines[14])
        self.assertEqual(label + "ours: the result of this card with the approved "
                         "weight, aged 15+", lines[15])
        self.assertEqual(16, len(lines))
        for line in lines:
            self.assertLessEqual(len(line), proposal_review.LINE_LIMIT)
        # (W) The same comparison writes nothing again.
        before = hashlib.sha256((root / bt.COMPARISON_FILE).read_bytes()).hexdigest()
        self.assertFalse(self.refresh(root))
        self.assertEqual(before, hashlib.sha256(
            (root / bt.COMPARISON_FILE).read_bytes()).hexdigest())

    def test_the_survey_year_has_no_year_flag(self):
        root = self.card("urban", URBAN, block(**{
            "WDI__SP.URB.TOTL.IN.ZS": ("found", 2024, {"urban": 58.0})}),
            weight=URBAN_WEIGHT)
        self.refresh(root)
        text = "\n".join(self.block_lines(root, "urban"))
        # (C) A value of the survey year has no flag; (W) the nearest year has.
        self.assertNotIn("before the survey", text)
        self.assertRegex(text, r"1 Urban +78\.8 +58\.0 +20\.8")
        (self.folder / benchmarks.CACHE_NAME).write_text(json.dumps(block(**{
            "WDI__SP.URB.TOTL.IN.ZS": ("found", 2021, {"urban": 58.0})})),
            encoding="utf-8")
        self.assertTrue(self.refresh(root))
        text = "\n".join(self.block_lines(root, "urban"))
        self.assertIn("flag 2021, 3 years before the survey", text)
        self.assertIn("WDI 2021", text)

    def test_the_empstat_card_shows_the_codes_of_ilostat(self):
        # Added (2026-10-08, empstat benchmark). Invented published values;
        # ILOSTAT has no value for code 3 (no employers in the answer).
        root = self.card("empstat", EMPSTAT, block(**{
            "WDI__SL.EMP.WORK.ZS": ("found", 2024, {"wage": 40.0}),
            "ILOSTAT__EMP_TEMP_SEX_STE_NB_A": ("found", 2024, {
                "wage": 44.0, "non_paid": 6.0, "employer": None, "self_employed": 36.0,
                "other": 9.0})}),
            weight=EMP_WEIGHT, age=EMP_AGE)
        self.assertTrue(self.refresh(root))
        lines = self.block_lines(root, "empstat")
        for line in lines:
            self.assertLessEqual(len(line), proposal_review.LINE_LIMIT)
        label = " " * proposal_review.CARD_LABEL
        start = lines.index(next(line for line in lines if "ILOSTAT 2024" in line))
        # (W) One line for each status with a value, in the order of the codes.
        self.assertRegex(lines[start + 1], r"^ {11}1 Paid employee +45\.0 +44\.0 +1\.0$")
        self.assertRegex(lines[start + 2], r"^ {11}2 Non-paid employee +5\.0 +6\.0 +-1\.0$")
        self.assertRegex(lines[start + 3], r"^ {11}4 Self-employed +35\.0 +36\.0 +-1\.0$")
        self.assertRegex(lines[start + 4], r"^ {11}5 Other +10\.0 +9\.0 +1\.0$")
        self.assertEqual(label + "source  ILOSTAT EMP_TEMP_SEX_STE_NB_A, ICSE-93 statuses",
                         lines[start + 5])
        # (C) No row for the status that ILOSTAT does not publish.
        self.assertFalse(any("3 Employer" in line for line in lines))
        # (W) [s] reads the rows: the self-employed share is covered.
        record = bt.read_record(root)
        self.assertEqual("ILOSTAT 2024, 4 rows", sc.covers(
            record[sc.STORED], "Compare the self-employed share with ILOSTAT."))

    def test_the_tables_of_one_card_line_up(self):
        root = self.card("lstatus", LSTATUS, block(**{
            "WDI__SL.UEM.TOTL.ZS": ("found", 2024, {"unemployment_rate": 8.0}),
            "ILOSTAT__EAP_DWAP_SEX_AGE_RT_A": ("found", 2023,
                                               {"labor_force_participation": 85.0})}),
            weight=LS_WEIGHT, age=LS_AGE)
        self.refresh(root)
        lines = self.block_lines(root, "lstatus")
        heads = [line for line in lines if line.strip().startswith("aged 15+")]
        self.assertEqual(2, len(heads))
        # (W) The column of ours starts at the same place in both tables,
        # though the second table has the longer label.
        self.assertEqual(heads[0].index(" ours"), heads[1].index(" ours"))
        rows = [line for line in lines if "unemployment rate" in line
                or "labor force participation" in line]
        self.assertEqual(rows[0].index("9.1"), rows[1].index("86.8") + 1)

    def test_a_missing_benchmark_gives_one_line(self):
        root = self.card("lstatus", LSTATUS, block(**{
            "WDI__SL.UEM.TOTL.ZS": ("found", 2024, {"unemployment_rate": 8.0}),
            "WDI__SL.EMP.TOTL.SP.ZS": ("none", None, {}),
            "ILOSTAT__EMP_DWAP_SEX_AGE_RT_A": ("failed", None, {})}),
            weight=LS_WEIGHT, age=LS_AGE)
        self.refresh(root)
        lines = self.block_lines(root, "lstatus")
        for line in lines:
            self.assertLessEqual(len(line), proposal_review.LINE_LIMIT)
        # A long line folds, so the words are compared with one space.
        text = " ".join(" ".join(lines).split())
        # (C) One line for each series with no value, the failed one too.
        self.assertEqual(1, text.count("SL.EMP.TOTL.SP.ZS: no value within 5 years "
                                       "of 2024"))
        self.assertEqual(1, text.count("EMP_DWAP_SEX_AGE_RT_A: the request failed; the "
                                       "next run asks the fetch question again"))
        # A series that the cache does not hold (an edit) is no value too.
        self.assertIn("UNE_DEAP_SEX_AGE_RT_A: no value", text)
        # (C) A cache with no stored series gives one line after the heading.
        root = self.card("urban", URBAN, {"year": 2024, "sources": {}},
                         weight=URBAN_WEIGHT)
        self.refresh(root)
        self.assertEqual(["COMPARE    stored series, computed by code (no tokens)",
                          " " * 11 + sc.NOT_HELD],
                         self.block_lines(root, "urban")[1:])

    def test_the_other_parts_of_comparison_json_stay(self):
        root = self.card("urban", URBAN, block(**{
            "WDI__SP.URB.TOTL.IN.ZS": ("found", 2024, {"urban": 58.0})}),
            weight=URBAN_WEIGHT)
        (root / bt.COMPARISON_FILE).write_text(json.dumps({
            "schema_version": "1.1", "variable": "urban", "survey_year": 2024,
            "rows": [{"source": "WDI", "indicator": "SP.URB.TOTL.IN.ZS", "year": 2024,
                      "published": 58.0, "ours": 78.8, "gap": 20.8,
                      "pairing": "a row of [s]", "key": "k"}]}), encoding="utf-8")
        self.refresh(root)
        record = bt.read_record(root)
        # (W) The row of [s] stays, after the stored part on the card.
        self.assertEqual(1, len(record["rows"]))
        self.assertEqual("1.2", record["schema_version"])
        text = "\n".join(self.block_lines(root, "urban"))
        self.assertLess(text.index("stored series"), text.index("a row of [s]"))

    def test_a_variable_outside_the_shortlist_and_a_run_with_no_context(self):
        root = self.card("weight", [1.0] * 40, block(), weight=[1.0] * 40)
        # (C) weight keeps its populations: no stored comparison.
        self.assertFalse(self.refresh(root))
        self.assertFalse((root / bt.COMPARISON_FILE).exists())
        root = self.card("male", MALE, block(), weight=[1.0] * 40)
        (root / "result.json").unlink()
        # (C) A card with no result (an unresolved card) gets no file.
        self.assertFalse(self.refresh(root))
        self.assertFalse((root / bt.COMPARISON_FILE).exists())
        (root / "result.json").write_text("{}", encoding="utf-8")
        # (W) With its result it gets one.
        self.assertTrue(self.refresh(root))
        (root / bt.COMPARISON_FILE).unlink()
        bt.clear()
        # (C) A run that asked no benchmark question computes nothing.
        self.assertFalse(self.refresh(root))
        self.assertFalse((root / bt.COMPARISON_FILE).exists())


# ---------------------------------------------------------------------------
# a covered request, the token question and its estimate (brief item 4)
# ---------------------------------------------------------------------------

LS_STORED = {
    "variable": "lstatus", "survey_year": 2024, "held": True,
    "groups": [{"source": "WDI", "year": 2024, "ids": ["SL.UEM.TOTL.ZS"], "words": [],
                "rows": [{"key": "unemployment_rate", "label": "unemployment rate",
                          "ours": 9.1, "published": 8.0, "gap": 1.1},
                         {"key": "employment_to_population",
                          "label": "employment to population", "ours": 78.9,
                          "published": 80.0, "gap": -1.1}]},
               {"source": "ILOSTAT", "year": 2023, "ids": ["UNE_DEAP_SEX_AGE_RT_A"],
                "words": [],
                "rows": [{"key": "unemployment_rate", "label": "unemployment rate",
                          "ours": 9.1, "published": 10.0, "gap": -0.9},
                         {"key": "labor_force_participation",
                          "label": "labor force participation", "ours": 86.8,
                          "published": None, "gap": None}]}]}


class TheCoverTests(unittest.TestCase):
    def test_a_request_that_the_stored_series_cover(self):
        # (W) The person names a stored source, or no source.
        self.assertEqual("ILOSTAT 2023, 1 row",
                         sc.covers(LS_STORED, "Compare the unemployment rate with ILOSTAT."))
        self.assertEqual("WDI 2024, ILOSTAT 2023, 3 rows",
                         sc.covers(LS_STORED, "Can you compare our estimates?"))
        self.assertEqual("WDI 2024, 2 rows",
                         sc.covers(LS_STORED, "compare with WDI 2024"))
        self.assertEqual("ILOSTAT 2023, 1 row",
                         sc.covers(LS_STORED, "Benchmark it against the ILO."))
        # One source with two years names both years once.
        two = {**LS_STORED, "groups": [*LS_STORED["groups"], {
            **LS_STORED["groups"][1], "year": 2022, "rows": [
                {"key": "labor_force_participation", "label": "labor force participation",
                 "ours": 86.8, "published": 85.0, "gap": 1.8}]}]}
        self.assertEqual("ILOSTAT 2023 and 2022, 2 rows",
                         sc.covers(two, "Compare with ILOSTAT."))
        # The male card may name a sex, and the urban card urban and rural.
        male = {**LS_STORED, "variable": "male"}
        self.assertIsNotNone(sc.covers(male, "Compare the female share with WDI."))
        urban = {**LS_STORED, "variable": "urban"}
        self.assertIsNotNone(sc.covers(urban, "Compare the urban and rural shares."))

    def test_a_request_outside_the_stored_series(self):
        for message in ("Compare with the official report.",
                        "Compare the unemployment rate of women with ILOSTAT.",
                        "Compare the youth unemployment rate with ILOSTAT.",
                        "Compare the 15 to 24 rate with WDI.",
                        "Compare the unemployment rate by region.",
                        "Compare the urban unemployment rate with ILOSTAT.",
                        "Compare the quarterly rates with ILOSTAT.",
                        "Compare with ILOSTAT 2019.",
                        "Compare with UNE_2EAP_SEX_AGE_RT_A.",
                        "Compare with the census.",
                        # A series that is not stored, with no refused word.
                        "Compare the informality rate with ILOSTAT.",
                        "Compare the NEET rate.",
                        "Compare the time-related underemployment rate with ILOSTAT.",
                        "Compare with the ILO modelled estimates.",
                        "What does the official report give?",
                        # A stored measure with no published value of ILOSTAT.
                        "Compare the labor force participation with ILOSTAT."):
            with self.subTest(message=message):
                # (C) Each one asks for more than the stored series hold.
                self.assertIsNone(sc.covers(LS_STORED, message))
        occup = {**LS_STORED, "groups": LS_STORED["groups"][1:]}
        # (C) A source with no stored value.
        self.assertIsNone(sc.covers(occup, "Compare with WDI."))
        # (C) No stored series, or no published value.
        self.assertIsNone(sc.covers({"variable": "lstatus", "held": False}, "Compare."))
        self.assertIsNone(sc.covers(None, "Compare."))
        empty = {**LS_STORED, "groups": [{**LS_STORED["groups"][1], "rows": [
            LS_STORED["groups"][1]["rows"][1]]}]}
        self.assertIsNone(sc.covers(empty, "Compare."))

    def test_each_word_of_a_covered_request_is_on_the_allow_list(self):
        # The labels, bases and source words of shortlist.py, with invented
        # published values of 2024.
        def stored(variable, *groups):
            labels = {key: label for key, label, _spec in shortlist.measure_rows(variable)}
            return {"variable": variable, "held": True, "survey_year": 2024, "groups": [
                {"source": source, "year": 2024, "ids": [ident], "words": words,
                 "rows": [{"key": key, "label": labels[key], "ours": 10.0,
                           "published": 11.0, "gap": -1.0} for key in keys]}
                for source, ident, words, keys in groups]}

        edu = stored("educat7", ("WDI", "SE.PRM.CUAT.ZS", [], ["at_least_3", "at_least_5"]))
        emp = stored("empstat", ("WDI", "SL.EMP.WORK.ZS", [], ["wage"]),
                     ("ILOSTAT", "EMP_TEMP_SEX_STE_NB_A", ["employees over the total"],
                      ["wage"]))
        urban = stored("urban", ("WDI", URBAN_WDI, [], ["urban"]))
        occup = stored("occup", ("ILOSTAT", "EMP_TEMP_SEX_OCU_NB_A",
                                 ["ISCO-08 major groups"],
                                 [f"occup_{code}" for code in range(1, 11)]))
        for record, message in (
                (edu, "Compare the literacy rate with WDI."),
                (edu, "Compare mean years of schooling."),
                (edu, "Compare the literacy rate with ILOSTAT."),
                (emp, "Compare the share of own-account workers with ILOSTAT."),
                (emp, "Compare the informal employment share."),
                (urban, "Compare the urban population growth rate with WDI."),
                (urban, "What does the official report give for the urban share?"),
                (urban, "Compare the unemployment rate with WDI."),
                # world is a word of a source name, but not a source alone.
                (urban, "Compare the urban share with the world."),
                (occup, "Compare the skill level shares with ILOSTAT.")):
            with self.subTest(variable=record["variable"], message=message):
                # (C) A word that is not a request word, a stored source, id or
                # year, the variable or a word of a stored measure.
                self.assertIsNone(sc.covers(record, message))
        for record, message, what in (
                (edu, "Compare educat7 with WDI.", "WDI 2024, 2 rows"),
                (edu, "Compare the primary complete share.", "WDI 2024, 2 rows"),
                (emp, "Compare the paid employee share with ILOSTAT.",
                 "ILOSTAT 2024, 1 row"),
                (emp, "Compare the employees over the total with ILOSTAT's figure.",
                 "ILOSTAT 2024, 1 row"),
                (urban, "Compare the urban share with WDI.", "WDI 2024, 1 row"),
                (urban, "What does the World Bank give for the urban share?",
                 "WDI 2024, 1 row"),
                (occup, "Compare the ISCO-08 major groups with ILOSTAT.",
                 "ILOSTAT 2024, 10 groups"),
                (occup, "Compare the share of managers.", "ILOSTAT 2024, 10 groups")):
            with self.subTest(variable=record["variable"], message=message):
                # (W) Each word is on the allow-list.
                self.assertEqual(what, sc.covers(record, message))


class Asked:
    """A screen with typed answers."""

    def __init__(self, *answers):
        self.held = list(answers)
        self.lines: list[str] = []
        self.screen = plan_page.Screen(say=self.lines.append, ask=self.ask)

    def ask(self, prompt):
        answer = self.held.pop(0) if self.held else None
        self.lines.append(prompt + ("" if answer is None else answer))
        return answer


class TheQuestionTests(unittest.TestCase):
    def test_the_words_of_the_mockup(self):
        held = Asked("")
        self.assertFalse(sc.question(held.screen, 29_640))
        self.assertEqual([
            "The information requested is not part of the stored series.",
            "Looking it up uses the agent: about 30,000 tokens a request, 3 to 6 requests",
            "(about 90,000 to 180,000 tokens).",
            "Type yes to use tokens to look it up (Enter skips): ",
            "No request was sent."], held.lines)

    def test_only_a_yes_sends(self):
        # CHANGED (2026-10-15, reply style): "sure" is a yes now, by the one
        # yes rule of ui.is_yes; "yes no" and "nope" are the new no answers.
        # Owner, 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
        # recognized", and the plan he approved added "sure".
        for answer, sent in (("yes", True), ("YES", True), ("y", True), ("", False),
                             ("no", False), ("sure", True), ("yes no", False),
                             ("nope", False), (None, False)):
            with self.subTest(answer=answer):
                held = Asked(answer)
                # (W) A yes; (C) any other answer and the end of input.
                self.assertEqual(sent, sc.question(held.screen, 12_000))
                self.assertEqual(not sent, "No request was sent." in held.lines)

    def test_a_covered_request_makes_no_estimate(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / bt.COMPARISON_FILE).write_text(json.dumps(
                {"variable": "lstatus", "stored": LS_STORED}), encoding="utf-8")
            held = Asked()

            def estimate():
                raise AssertionError("a covered request made an estimate")

            # (C) Covered: one line, and nothing is sent or asked.
            self.assertFalse(sc.gate(held.screen, root, "lstatus",
                                     "Compare the unemployment rate with ILOSTAT.",
                                     estimate))
            self.assertEqual(["The stored comparison for lstatus is on the card above "
                              "(ILOSTAT 2023, 1 row). No tokens are needed."], held.lines)
            # (W) Not covered: the question, with the estimate.
            held = Asked("yes")
            self.assertTrue(sc.gate(held.screen, root, "lstatus",
                                    "Compare with the official report.", lambda: 41_200))
            self.assertIn("about 41,000 tokens a request", " ".join(held.lines))

    def test_the_estimate_comes_from_the_last_request_of_the_conversation(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "2026-10-04.jsonl"
            rows = [{"agent": "card-conversation", "attempt_id": "b1-urban",
                     "input_tokens": 20_000},
                    {"agent": "card-conversation", "attempt_id": "b1-urban",
                     "input_tokens": 31_234},
                    {"agent": "card-conversation", "attempt_id": "b1-urban",
                     "input_tokens": None, "status": "interrupted"},
                    {"agent": "card-conversation", "attempt_id": "b2-urban",
                     "input_tokens": 90_000},
                    {"agent": "GEO", "attempt_id": "b1-urban", "input_tokens": 80_000}]
            log.write_text("\n".join(json.dumps(row) for row in rows) + "\nnot json\n",
                           encoding="utf-8")
            # (W) The last row of the conversation with input tokens.
            self.assertEqual(31_234, sc.last_input_tokens(
                log, agent="card-conversation", attempt_id="b1-urban"))
            # (C) Another conversation, another agent, or no log: not used.
            self.assertIsNone(sc.last_input_tokens(log, agent="card-conversation",
                                                   attempt_id="b3-urban"))
            self.assertIsNone(sc.last_input_tokens(Path(folder) / "none.jsonl",
                                                   agent="x", attempt_id="y"))
        # The size of an opening: 400 characters of text and tools, 4 a token.
        tools = [{"name": "t"}]
        chars = 100 + len(json.dumps(tools, separators=(",", ":"))) + 280
        self.assertEqual(-(-chars // 4), sc.opening_tokens("s" * 100, tools, "o" * 280))
        # The dry runner sends nothing.
        runner = sc.dry_factory()("company", "system", tools, None)
        with self.assertRaises(AssertionError):
            runner.run_turn("text")


# ---------------------------------------------------------------------------
# [s] on a GEO card through the front door (brief items 3 and 4)
# ---------------------------------------------------------------------------

URBAN_WDI = "SP.URB.TOTL.IN.ZS"
URBAN_SHARE = round(100 * 52 / 66, 1)
COVERED_MESSAGE = "Compare the urban share with WDI."
REPORT_MESSAGE = "Compare the urban share with the official report."
WOMEN_MESSAGE = "Compare the urban share of women with WDI."
# Messages that name a source and hold no word of compare or benchmark.
SOURCE_MESSAGE = "What does the official report give for the urban share?"
STORED_SOURCE_MESSAGE = "What does WDI give for the urban share?"


class TheConversationTests(unittest.TestCase):
    """The GEO run of test_section_run with a yes to the fetch. The run's
    store and the card's result are the 40 invented people of URBAN."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        bt.clear()
        self.addCleanup(bt.clear)
        self.opener = compare_tests.Opener(wdi={
            URBAN_WDI: [(2023, 58.0)], "SP.POP.TOTL": [(2024, 1_000_000.0)],
            "SP.POP.1564.TO": [(2024, 600_000.0)], "SP.POP.65UP.TO": [(2024, 100_000.0)]})
        store = Store(weight=URBAN_WEIGHT)

        def bind(survey, _store):
            found = bt.context_of(survey)
            if found is not None:
                found.store = store

        self.dry: list[int] = []
        # Added (2026-10-07, cost): the mode of each dry session.
        self.dry_modes: list[str] = []
        real = sc.dry_tokens

        def dry_tokens(session):
            self.dry.append(real(session))
            self.dry_modes.append(session.mode)
            return self.dry[-1]

        for target, name, value in (
                (bt, "OPENER", self.opener), (bt, "bind_store", bind),
                (bt, "card_values", lambda *_a, **_k: (lambda: list(URBAN))),
                (sc, "dry_tokens", dry_tokens)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_geo(self, *messages, talk_with=None):
        """The run: the plan and questionnaire yes, a yes to the fetch, [a] on
        subnatid1, [s] on urban with the messages (the token answers in
        between), an empty line, then [a] on urban. CHANGED (2026-10-08, no
        word triggers): ``talk_with`` gives the calls of each turn (None: no
        call)."""
        script = run_tests.Script(tokens=(31_234, 200))
        script.talk_with = talk_with or (lambda opening, first: [])
        script.talk_reply = "The report is not in Doc."
        self.assertTrue(bt.needs_fetch(self.case.survey))
        answers = ["yes", "yes", "yes", "a", "s", *messages, "", "a"]
        ask, lines = self.case.answers(*answers)
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = harmonize.run(
                self.case.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="GEO"),
                section="GEO")
        kinds = [item.get("kind") for item in script.sessions]
        return code, lines, kinds

    def talk_rows(self):
        log = self.case.work / "request-log"
        return [json.loads(line) for path in sorted(log.glob("*.jsonl"))
                for line in path.read_text(encoding="utf-8").splitlines()
                if json.loads(line).get("agent") == card_conversation.TALK_AGENT_NAME]

    def estimates(self):
        """A spy on card_conversation.conversation_tokens: the mode and the
        tokens of each estimate of the token question (Added 2026-10-08, no
        word triggers)."""
        seen: list[tuple[str, int]] = []
        real = card_conversation.conversation_tokens

        # CHANGED (2026-10-27, the card agent): the session has no mode, so
        # the spy keeps the label "talk" for every estimate. It kept the
        # mode of the session. Owner, 2026-10-26: "Yes please".
        def spy(session):
            seen.append(("talk", real(session)))
            return seen[-1][1]

        patch = mock.patch.object(card_conversation, "conversation_tokens", spy)
        patch.start()
        self.addCleanup(patch.stop)
        return seen

    def test_the_card_shows_the_block_and_the_message_goes_to_the_agent(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_the_card_shows_the_block_and_a_covered_request_sends_nothing.
        # It asserted that the words of COVERED_MESSAGE were covered by the
        # stored comparison: one COVERED line, no conversation and no
        # request. Code reads no word of the message now, so the message goes
        # to the agent of question mode. (C) The agent calls no comparison
        # tool, so no token question comes and no dry session is built.
        code, lines, kinds = self.run_geo(COVERED_MESSAGE)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # (W) The urban card shows the stored block, computed by code, with
        # the year flag of 2023.
        card = text[text.index(run_tests.TITLES["urban"]):]
        self.assertIn("COMPARE    stored series, computed by code (no tokens)", card)
        self.assertRegex(card, rf"1 Urban +{URBAN_SHARE} +58\.0 +"
                               rf"{URBAN_SHARE - 58.0:.1f}\n")
        self.assertIn("source  WDI SP.URB.TOTL.IN.ZS", card)
        self.assertIn("flag 2023, 1 year before the survey", card)
        self.assertNotIn("No tokens are needed.", text)
        self.assertNotIn(sc.QUESTION, text)
        self.assertEqual(1, kinds.count("card_conversation_task"))
        self.assertEqual(1, len(self.talk_rows()))
        self.assertEqual([], self.dry)
        self.assertIn("urban approved", text)
        # The fetch kept the stored series; the WDI request held the id.
        cache = benchmarks.read_cache(benchmarks.cache_path(self.case.survey))
        self.assertTrue(shortlist.held(cache))
        self.assertIn(URBAN_WDI, next(url for url in self.opener.urls
                                      if "api.worldbank.org" in url))

    def test_the_token_question_comes_at_the_call_with_its_estimate(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_the_token_question_and_its_estimate. It asserted three
        # questions before the messages (REPORT_MESSAGE, REPORT_MESSAGE,
        # WOMEN_MESSAGE), "No request was sent." after Enter, two dry
        # sessions and one request. Now each message is sent, and the
        # question comes at the comparison tool of each turn.
        seen = self.estimates()
        search = [(bt.SEARCH_WDI_TOOL, {"words": "urban population"})]
        code, lines, kinds = self.run_geo(
            REPORT_MESSAGE, "", REPORT_MESSAGE, "yes", WOMEN_MESSAGE, "",
            talk_with=lambda opening, first: list(search))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        questions = [index for index, line in enumerate(lines)
                     if line.startswith(sc.QUESTION)]
        self.assertEqual(3, len(questions))
        self.assertEqual(3, text.count(sc.CALL_LEAD))
        self.assertNotIn(sc.NOT_STORED, text)
        # (C) Enter at the first question: the tool is refused.
        self.assertEqual(sc.QUESTION, lines[questions[0]])
        self.assertEqual(sc.CALL_SKIPPED, lines[questions[0] + 1])
        # The first estimate, with no request in the log yet, is the size of
        # the opening of this session. No dry session is built.
        self.assertEqual([], self.dry)
        self.assertEqual("talk", seen[0][0])
        each = max(1000, round(seen[0][1] / 1000) * 1000)
        self.assertIn(f"about {each:,} tokens a request, 3 to 6 requests",
                      " ".join(lines[questions[0] - 3:questions[0]]))
        # (W) The yes runs the tool. Every message is one request.
        self.assertEqual(sc.QUESTION + "yes", lines[questions[1]])
        self.assertEqual(1, kinds.count("card_conversation_task"))
        self.assertEqual(3, len(self.talk_rows()))
        # (W) A later estimate is the input tokens of the conversation's last
        # request in the request log: 31,234, about 31,000.
        self.assertIn("about 31,000 tokens a request, 3 to 6 requests",
                      " ".join(lines[questions[1] - 3:questions[1]]))
        self.assertIn("(about 93,000 to 186,000 tokens).", lines[questions[2] - 1])
        self.assertIn("urban approved", text)

    def test_a_named_source_asks_nothing_before_the_message(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_named_source_with_no_compare_word_asks_first. It asserted
        # that a message that named a source got the token question before
        # it was sent, and that STORED_SOURCE_MESSAGE was covered (one
        # COVERED line, nothing sent). (C) The words of a message ask
        # nothing now: the three messages go to the agent with no question.
        code, lines, kinds = self.run_geo(
            SOURCE_MESSAGE, STORED_SOURCE_MESSAGE, SOURCE_MESSAGE)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn(sc.QUESTION, text)
        self.assertNotIn("No tokens are needed.", text)
        self.assertEqual(1, kinds.count("card_conversation_task"))
        self.assertEqual(3, len(self.talk_rows()))
        self.assertIn("urban approved", text)

    def test_a_change_after_a_question_names_the_size_of_the_one_session(self):
        # Added (2026-10-07, cost). A question opens a question session, and
        # its request logs 31,234 input tokens. A change then starts a
        # change session, so its token question names the size of a change
        # session of the card, not 31,000, the size of the question session.
        # CHANGED (2026-10-08, no word triggers): the test was
        # test_a_change_after_a_question_names_the_size_of_a_change_session.
        # CHANGE_WITH_SOURCE opened change mode by its words, and the
        # question came before it with the size of a dry change session
        # (dry_modes [change]). Now the agent of question mode calls
        # request_change, and the question comes at the first comparison
        # tool of the change session, with the size of its own opening.
        # CHANGED (2026-10-27, the card agent): one session holds the
        # question and the change, so the estimate of the change is the
        # logged request of that session (about 31,000), as for every later
        # message. The test asserted a second (change) session, CHANGE_SENT
        # and an estimate of the opening of the change session, not 31,000.
        # Owner, 2026-10-26: "Yes please" (one session).
        seen = self.estimates()
        search = (bt.SEARCH_WDI_TOOL, {"words": "urban population"})

        def turns(opening, first):
            message = opening.get("person_message") or opening.get("text")
            return [] if message == QUESTION_FIRST else [search]

        code, lines, kinds = self.run_geo(
            QUESTION_FIRST, CHANGE_WITH_SOURCE, "", REPORT_MESSAGE, "",
            talk_with=turns)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        questions = [index for index, line in enumerate(lines)
                     if line.startswith(sc.QUESTION)]
        self.assertEqual(2, len(questions))
        self.assertEqual(1, kinds.count("card_conversation_task"))
        self.assertFalse(hasattr(card_conversation, "CHANGE_SENT"))
        for index in questions:
            self.assertIn("about 31,000 tokens a request, 3 to 6 requests",
                          " ".join(lines[index - 3:index]))
        self.assertEqual(["talk", "talk"], [label for label, _tokens in seen])
        self.assertEqual([], self.dry)
        self.assertIn("urban approved", text)


# A question with no word of compare and no change word, and a change that
# names a source with no word of compare (Added 2026-10-07, cost). CHANGED
# (2026-10-08, no word triggers): the words no longer matter; the scripted
# agent decides.
QUESTION_FIRST = "Which column holds the urban code?"
CHANGE_WITH_SOURCE = "Use the WDI definition of urban."


# ---------------------------------------------------------------------------
# the note of the lstatus card (benchmark_compare.compare_card)
# ---------------------------------------------------------------------------


class TheNoteTests(unittest.TestCase):
    """compare_card on the lstatus fixture of test_section_session.py."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        bt.clear()
        self.addCleanup(bt.clear)
        self.folder = self.root / "Work" / "harmonization"
        self.card = self.folder / "variables" / "lstatus" / "attempts" / "a1"
        self.card.mkdir(parents=True)
        (self.card / "proposal.json").write_text('{"variable": "lstatus"}',
                                                 encoding="utf-8")
        (self.card / bt.COMPARISON_FILE).write_text(json.dumps(
            {"variable": "lstatus", "stored": LS_STORED}), encoding="utf-8")
        bt.register(bt.RunContext(survey=self.root, folder=self.folder,
                                  country="TST", year=2024, lookups=True,
                                  opener=no_web,
                                  store=compare_tests.Store(weight=compare_tests.WEIGHT,
                                                            age=compare_tests.AGE)))

    def compare(self, note, *answers, runner_factory=no_runner):
        held = Asked(*answers)
        started: list[str] = []
        changed = benchmark_compare.compare_card(
            self.root, compare_tests.Payload(self), self.card, note,
            section="LS_POINTER", column_loader=None, runner_factory=runner_factory,
            screen=held.screen, after_turn=lambda: started.append("closed"),
            before_turn=lambda: started.append("started"))
        return changed, held.lines, started

    def test_a_covered_note_sends_nothing(self):
        changed, lines, started = self.compare(
            "Compare the unemployment rate with ILOSTAT.")
        # (C) One line, no question, no runner and no live line.
        self.assertFalse(changed)
        self.assertEqual(["The stored comparison for lstatus is on the card above "
                          "(ILOSTAT 2023, 1 row). No tokens are needed."], lines)
        self.assertNotIn("started", started)

    def test_another_note_asks_the_token_question(self):
        changed, lines, started = self.compare(
            "Compare the youth unemployment rate with ILOSTAT.", "")
        # (C) Enter: no runner is built (no_runner raises), nothing is sent.
        self.assertFalse(changed)
        self.assertEqual(sc.NOT_STORED, lines[0])
        self.assertRegex(" ".join(lines), r"about [0-9,]+ tokens a request, 3 to 6 "
                                          r"requests")
        self.assertEqual("No request was sent.", lines[-1])
        self.assertNotIn("started", started)
        # (W) A yes builds the session, which sends its request.
        built: list = []

        def factory(_provider, system, tools, dispatch, *, observer=None):
            built.append(compare_tests.CallsRunner(dispatch, observer, [[]],
                                                   "ILOSTAT has no youth rate here."))
            return built[-1]

        changed, lines, started = self.compare(
            "Compare the youth unemployment rate with ILOSTAT.", "yes",
            runner_factory=factory)
        self.assertEqual(1, len(built))
        self.assertEqual(1, built[0].requests)
        self.assertEqual(["closed", "started", "closed"], started)
        self.assertIn("ILOSTAT has no youth rate here.", " ".join(lines))


# ---------------------------------------------------------------------------
# the search of the agent and the fetch question
# ---------------------------------------------------------------------------


class TheSearchTests(compare_tests.CardCase):
    def test_the_stored_series_of_the_variable_come_first(self):
        tools = self.tools(opener=compare_tests.Opener())
        hits, _key = self.call(tools, bt.SEARCH_ILOSTAT_TOOL,
                               words="working-age population participation")
        ids = [item["id"] for item in hits["series"]]
        marked = [item["id"] for item in hits["series"] if item.get("shortlist")]
        # (W) The stored series of lstatus come first, marked, then the
        # catalogue with no repeat. In the catalogue alone the education series
        # scores best (working, age, population), so it would come first.
        # CHANGED (2026-10-25, benchmark counts): the stored series of lstatus
        # are the four count series, and the three rate series that they
        # replaced stay in the search. The working-age population scores best
        # (working, age, population), the employment to population ratio and
        # the participation rate score 2, and the rest score 1 (age), stored
        # series first on a tie. It was the three rate series (EMP_DWAP,
        # EAP_DWAP, UNE_DEAP), then the education series at ids[3]. Owner,
        # 2026-10-25: "So can we pull the counts instead of the percent".
        self.assertEqual(["POP_XWAP_SEX_AGE_NB_A", "EMP_DWAP_SEX_AGE_RT_A",
                          "EAP_DWAP_SEX_AGE_RT_A", "EMP_TEMP_SEX_AGE_NB_A",
                          "UNE_TUNE_SEX_AGE_NB_A", "EAP_TEAP_SEX_AGE_NB_A",
                          "UNE_DEAP_SEX_AGE_RT_A"], marked)
        self.assertEqual(marked, ids[:7])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual("POP_XWAP_SEX_AGE_EDU_NB_A", ids[7])
        catalogue = benchmarks.search_catalogue(
            benchmarks.load_catalogue(self.folder / benchmarks.CATALOGUE_NAME,
                                      "ilostat", opener=no_web)[0],
            "working-age population participation")
        self.assertEqual("POP_XWAP_SEX_AGE_EDU_NB_A", catalogue[0]["id"])
        # (C) The stored series of another variable are not marked first.
        self.assertNotIn("EMP_TEMP_SEX_OCU_NB_A", ids)
        self.assertNotIn("POP_XWAP_SEX_AGE_EDU_NB_A", marked)


class TheFetchQuestionTests(unittest.TestCase):
    def test_a_cache_from_before_the_stored_series_asks_again(self):
        case = run_tests.SectionRunTests(methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        cache = benchmarks.cache_path(case.survey)
        cache.parent.mkdir(parents=True, exist_ok=True)
        old = {"year": 2024, "sources": {"wdi": {"values": {"SP.POP.TOTL": 3.0}}}}
        cache.write_text(json.dumps(old), encoding="utf-8")
        # (C) A cache with the population and no stored series: the fetch
        # question of today comes again.
        self.assertTrue(bt.needs_fetch(case.survey))
        # (W) The same cache with the stored series asks nothing.
        cache.write_text(json.dumps({**old, shortlist.BLOCK: {"series": {}}}),
                         encoding="utf-8")
        self.assertFalse(bt.needs_fetch(case.survey))


if __name__ == "__main__":
    unittest.main()
