"""The count table of the lstatus, educat7 and empstat cards
(stored_compare.compute and count_lines, benchmark_tools.card_count,
benchmark_tools.needs_fetch).

Added (2026-10-25, benchmark counts). Owner, 2026-10-25: "So can we pull the
counts instead of the percent"; on the lstatus mockup: "Yes that looks good
to me!"; "Even for education, can we disaggregate the one from ILO, the
typology for education?"; on the education mockup: "Yes do it"; and the
scope: "lstatus, educat7, empstat". The spec is
gld-designs/benchmark-counts/SPEC.md; the tests follow its section 4.

The ILOSTAT answers are the real GEO 2024 answers of
Codes/benchmarks/tests/fixtures/ilostat_geo_2024 (public aggregates). Every
survey row, weight, age and WDI value here is invented. The weights give the
invented ours of the mockups of the spec. The module refuses a network
socket, so no test touches the network, and no model runner is built. (C)
marks a test that a check stops a fault, (W) a test that correct work gets
through.
"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import random
import re
import socket
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import ilostat_fixtures as ilo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import section_session  # noqa: E402
import shortlist  # noqa: E402
import stored_compare as sc  # noqa: E402
import theme  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;]*m")

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a count table test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def no_runner(*_args, **_kwargs):
    raise AssertionError("a model runner was built")


class Store:
    """The approved columns of a run."""

    def __init__(self, **columns):
        self.columns = columns

    def __contains__(self, name):
        return name in self.columns

    def column(self, name):
        return self.columns.get(name)


class Screen:
    """The screen of the mockups: no color, and "!" for a flag."""

    marks = {"flag": "!"}

    def c(self, _color, text):
        return text


def column(groups, *, young=5):
    """(result, weight, age) of an invented card: for each (codes, people,
    weight) the people aged 30, with the codes in turn; then ``young`` people
    aged 12 with code 1 and weight 9 (outside every age group)."""
    values, weights, ages = [], [], []
    for codes, people, weight in groups:
        for index in range(people):
            values.append(codes[index % len(codes)])
            weights.append(weight)
            ages.append(30)
    values += [1] * young
    weights += [9.0] * young
    ages += [12] * young
    return values, weights, ages


# The invented ours of the mockups (SPEC.md section 2), as weighted people.
# lstatus: 40 employed of weight 46,015 = 1,840,600; 40 unemployed of 3,197.5
# = 127,900; 40 outside the labor force of 25,165 = 1,006,600.
LSTATUS = column([([1], 40, 46_015.0), ([2], 40, 3_197.5), ([3], 40, 25_165.0)])
# educat7: codes 1-2 40 of 275 = 11,000; 3-4 40 of 4,005 = 160,200; 5 40 of
# 26,000 = 1,040,000; 6 40 of 12,625 = 505,000; 7 40 of 21,855 = 874,200.
EDUCAT7 = column([([1, 2], 40, 275.0), ([3, 4], 40, 4_005.0), ([5], 40, 26_000.0),
                  ([6], 40, 12_625.0), ([7], 40, 21_855.0)])
# empstat: 1 40 of 24,375 = 975,000; 2 40 of 2,002.5 = 80,100; 3 40 of 1,125 =
# 45,000; 4 40 of 18,012.5 = 720,500; 5 30 of 20 = 600.
EMPSTAT = column([([1], 40, 24_375.0), ([2], 40, 2_002.5), ([3], 40, 1_125.0),
                  ([4], 40, 18_012.5), ([5], 30, 20.0)])
DATA = {"lstatus": LSTATUS, "educat7": EDUCAT7, "empstat": EMPSTAT}

# The blocks of SPEC.md section 2, as the new code draws them for the same
# inputs. Each line but the limit flag of lstatus and empstat is the line of
# the mockup. The limit flag follows the rule of SPEC.md section 3.3 ("name
# every share whose gap is above 0.3 points, and, with a same total only,
# every count row whose gap is above 1% of its ILO value"). The mockup flags
# name only some of those rows: unemployed (-13.0%) is not in the lstatus
# mockup, and paid employee (+1.5%, share +0.8), non-paid employee (-5.4%)
# and employer (+1.7%) are not in the empstat mockup.
# CHANGED (2026-10-25, benchmark counts, fix round 1): the column "ours" of
# the educat7 and empstat tables is 10 wide, not 11 as in the mockups. The
# mockup lines are 87 columns after the label column, and the styled screen
# adds 2, so they were 100 columns, above LINE_LIMIT (99).
LSTATUS_BLOCK = """\
COMPARE    stored series, computed by code (no tokens)
           people aged 15+                      ours  ILOSTAT 2024       gap   gap %
           total aged 15+                  2,975,100     2,975,247      -147    0.0%
             employed                      1,840,600     1,821,308   +19,292   +1.1%
             unemployed                      127,900       146,968   -19,068  -13.0%
             outside the labor force       1,006,600     1,006,971      -371    0.0%

           rates from the counts                ours  ILOSTAT 2024       gap
           unemployment rate                     6.5           7.5      -1.0
           employment to population             61.9          61.2      +0.7
           labor force participation            66.2          66.2       0.0

           source  ILOSTAT EMP_TEMP_SEX_AGE_NB_A, UNE_TUNE_SEX_AGE_NB_A, EAP_TEAP_SEX_AGE_NB_A,
             POP_XWAP_SEX_AGE_NB_A (labour force survey, published in thousands)
           same total: ours is within 0.1% of the ILO total, so the survey and the weights are
             the same. A gap in the table is a definition or coding difference.
           ! employed differs by 1.1% and unemployed by 13.0% (limit 1%), the unemployment rate
             by 1.0 point and the employment to population ratio by 0.7 points (limit 0.3).
           ours: the result of this card with the approved weight, aged 15+"""
EDUCAT7_BLOCK = """\
COMPARE    stored series, computed by code (no tokens)
           people aged 25+                 ISCED educat7      ours  ILOSTAT 2024      gap   gap %
           total aged 25+                                2,590,400     2,590,616     -216    0.0%
             less than primary              X, 0     1-2    11,000        10,493     +507   +4.8%
             primary or lower secondary      1-2     3-4   160,200       157,567   +2,633   +1.7%
             upper secondary                   3       5 1,040,000     1,052,796  -12,796   -1.2%
             post-secondary, short tertiary  4-5       6   505,000       496,631   +8,369   +1.7%
             bachelor or more                6-8       7   874,200       873,129   +1,071   +0.1%

           shares from the counts                             ours  ILOSTAT 2024      gap
           at least completed primary                         99.6          99.6      0.0
           at least upper secondary                           93.4          93.5     -0.1

           source  ILOSTAT POP_XWAP_SEX_AGE_EDU_NB_A, ISCED-11 levels (labour force survey,
             published in thousands)
           same total: ours is within 0.1% of the ILO total, so the survey and the weights are
             the same.
           ! educat7 7 also holds an incomplete university. ILO counts that person by the last
             level completed, mostly ISCED 3 or 4. A gap in the last three rows can come from
             this.
           ours: the result of this card with the approved weight, aged 25+"""
EMPSTAT_BLOCK = """\
COMPARE    stored series, computed by code (no tokens)
           employed aged 15+                ICSE empstat      ours  ILOSTAT 2024      gap   gap %
           total employed aged 15+                       1,821,200     1,821,308     -108    0.0%
             paid employee                     1       1   975,000       960,393  +14,607   +1.5%
             non-paid employee                 5       2    80,100        84,633   -4,533   -5.4%
             employer                          2       3    45,000        44,258     +742   +1.7%
             self-employed                     3       4   720,500       312,583 +407,917 +130.5%
             other                          4, 6       5       600       419,440 -418,840  -99.9%

           share of the employed                              ours  ILOSTAT 2024      gap
           paid employee                                      53.5          52.7     +0.8
           non-paid employee                                   4.4           4.6     -0.2
           employer                                            2.5           2.4      0.0
           self-employed                                      39.6          17.2    +22.4
           other                                               0.0          23.0    -23.0

           source  ILOSTAT EMP_TEMP_SEX_STE_NB_A, ICSE-93 statuses (labour force survey,
             published in thousands)
           same total: ours is within 0.1% of the ILO total, so the survey and the weights are
             the same. A gap in the table is a definition or coding difference.
           ! paid employee differs by 1.5%, non-paid employee by 5.4%, employer by 1.7%,
             self-employed by 130.5% and other by 99.9% (limit 1%), the share of paid
             employee by 0.8 points, the share of self-employed by 22.4 points and the share
             of other by 23.0 points (limit 0.3). ICSE-93 group 6 is "not classifiable by
             status".
           ours: the result of this card with the approved weight, the employed aged 15+"""
BLOCKS = {"lstatus": LSTATUS_BLOCK, "educat7": EDUCAT7_BLOCK, "empstat": EMPSTAT_BLOCK}

# An invented WDI answer: the population (so the fetch has no failed request)
# and the WDI rates of lstatus.
WDI = {"SP.POP.TOTL": [(2024, 3_700_000.0)], "SP.POP.1564.TO": [(2024, 2_400_000.0)],
       "SP.POP.65UP.TO": [(2024, 600_000.0)], "SL.UEM.TOTL.ZS": [(2024, 8.0)],
       "SL.EMP.TOTL.SP.ZS": [(2024, 60.0)]}

_CACHE: dict = {}


def fixture_cache() -> dict:
    """benchmarks.json of a fetch from the GEO 2024 fixtures (built once)."""
    if not _CACHE:
        with tempfile.TemporaryDirectory() as folder, \
                contextlib.redirect_stdout(io.StringIO()):
            _CACHE.update(benchmarks.build_cache(Path(folder), country="GEO", year=2024,
                                                 opener=ilo.Opener(wdi=WDI),
                                                 consented=True)["cache"])
    return json.loads(json.dumps(_CACHE))


def drawn(lines) -> str:
    """The lines of the block with the label column, as the card prints them."""
    return "\n".join(("COMPARE    " if index == 0 else " " * 11) + line
                     if line else "" for index, line in enumerate(lines))


def ilostat_part(record):
    """The record with the ILOSTAT part only: the mockups show no WDI table."""
    return {**record, "groups": [group for group in record["groups"]
                                 if group["source"] == "ILOSTAT"], "missing": []}


class CountCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        bt.clear()
        self.addCleanup(bt.clear)

    def compute(self, variable, data=None, cache=None, **store):
        values, weights, ages = data or DATA[variable]
        found = bt.register(bt.RunContext(
            survey=Path(self._tmp.name), folder=Path(self._tmp.name), country="GEO",
            year=2024, lookups=True, opener=None,
            store=Store(**({"weight": weights, "age": ages} | store))))
        return sc.compute(found, cache if cache is not None else fixture_cache(),
                          variable, lambda: list(values))


class TheMockupTests(CountCase):
    """Items 1 and 10: each block gives the layout of the mockup line by line,
    and each line fits 99 columns with no "..."."""

    def test_each_block_is_the_mockup(self):
        for variable, block in BLOCKS.items():
            with self.subTest(variable=variable):
                record = self.compute(variable)
                lines = sc.lines(Screen(), ilostat_part(record))
                self.assertEqual(block, drawn(lines))
                for line in drawn(lines).splitlines():
                    self.assertLessEqual(len(line), proposal_review.LINE_LIMIT)
                    self.assertNotIn("...", line)

    def test_the_record_holds_the_counts_and_the_groups_of_before(self):
        record = self.compute("lstatus")
        group = next(item for item in record["groups"] if item["source"] == "ILOSTAT")
        # (W) The present rows of the ILOSTAT group stay, with their keys; the
        # published values now come from the counts.
        self.assertEqual([("unemployment_rate", 6.5, 7.5, -1.0),
                          ("employment_to_population", 61.9, 61.2, 0.7),
                          ("labor_force_participation", 66.2, 66.2, 0.0)],
                         [(row["key"], row["ours"], row["published"], row["gap"])
                          for row in group["rows"]])
        self.assertTrue(group["counts"])
        self.assertEqual(2_975_100, record["counts"]["total"]["ours"])
        self.assertEqual(1_006_971, record["counts"]["rows"][2]["ilo"])
        # (W) The [s] check still reads the rows, and the words of the table.
        self.assertEqual("ILOSTAT 2024, 3 rows", sc.covers(
            ilostat_part(record), "Compare the unemployment rate with ILOSTAT."))
        self.assertEqual("ILOSTAT 2024, 3 rows", sc.covers(
            ilostat_part(record), "Compare the employed and the unemployed counts."))
        # (C) A word outside the table still gets the token question.
        self.assertIsNone(sc.covers(ilostat_part(record), "Compare informality."))


class TheTotalTests(unittest.TestCase):
    """Item 2: the same total and the different total, both sides of 0.1%."""

    def counts(self, ours_total, ilo_total=1_000_000):
        return {"source": "ILOSTAT", "year": 2024, "ids": ["X_A"], "head": "people aged 15+",
                "total_label": "total aged 15+", "label_width": 30, "gap_width": 10,
                "total": {"ours": ours_total, "ilo": ilo_total}, "rows": [],
                "shares": [], "same_tail": True, "limit_flag": True,
                "shares_head": "rates from the counts", "people": "aged 15+"}

    def text(self, counts):
        return " ".join(" ".join(sc.count_lines("! ", counts, "lstatus")).split())

    def test_the_limit_is_0_1_percent_of_the_ilo_total(self):
        # (W) 1,000 people of 1,000,000 is 0.1%: the same total, both ways.
        for ours in (1_001_000, 999_000):
            self.assertIn(sc.SAME_TOTAL + sc.SAME_TAIL, self.text(self.counts(ours)))
        # (C) 1,001 people is above 0.1%: a different total, both ways.
        # CHANGED (2026-10-25, benchmark counts, fix round 2): the percent is
        # "0.1001", not "0.10". "0.10" read as the 0.1% limit of the same total.
        for ours in (1_001_001, 998_999):
            text = self.text(self.counts(ours))
            self.assertNotIn("same total", text)
            self.assertIn("different total: ours differs from the ILO total by 0.1001% "
                          "(1,001 people), so the weights or the survey round differ. "
                          "Compare the shares, not the counts.", text)
        self.assertIn("by 5.0% (50,000 people)", self.text(self.counts(950_000)))
        # Added (2026-10-25, benchmark counts, fix round 2). (W) A percent
        # below 1 that 2 decimals show above the limit keeps 2 decimals.
        self.assertIn("by 0.25% (2,500 people)", self.text(self.counts(1_002_500)))


def wide_counts(variable, ours, ilo, *, shares=True):
    """A count record of a large invented country: the rows of the variable,
    with the people ``ours`` and ``ilo`` in turn, and shares of 100.0 and
    0.5 (the widest share cells)."""
    spec = shortlist.COUNT_TABLES[variable]
    rows = [{"key": row["key"], "label": row["label"], "isced": row.get("isced"),
             "shown": row.get("shown"), "ours": mine, "ilo": published, "small": False}
            for row, mine, published in zip(spec["rows"], ours, ilo)]
    return {"source": "ILOSTAT", "year": 2024, "year_flag": None, "ids": ["X_A"],
            "words": None, "data_source": "BA:1", "head": spec["head"],
            "total_label": spec["total"],
            "code_heads": list(spec["code_heads"]) if spec["code_heads"] else None,
            "label_width": spec["label_width"], "gap_width": spec["gap_width"],
            "total": {"ours": sum(ours), "ilo": sum(ilo)}, "rows": rows, "extra": [],
            "blank": None, "shares_head": spec["shares_head"],
            "shares": [{"key": share["key"], "label": share["label"],
                        "flag": share["flag"], "ours": 100.0, "ilo": 0.5}
                       for share in spec["shares"]] if shares else [],
            "limit_flag": spec["limit_flag"], "same_tail": spec["same_tail"],
            "note": spec["note"], "group6": False, "group6_row": None,
            "people": spec["people"]}


# Invented countries at the scale of real ones (Added 2026-10-25, benchmark
# counts, fix round 2). The people have 8 to 12 digits, and the row gaps 7
# to 12 digits.
WIDE = {
    "empstat 48 million employed": ("empstat",
        [30_000_000, 2_000_000, 1_500_000, 13_000_000, 1_700_000],
        [28_800_000, 2_100_000, 1_400_000, 12_500_000, 3_000_000]),
    "empstat 550 million employed": ("empstat",
        [130_000_000, 60_000_000, 9_000_000, 280_000_000, 71_000_000],
        [125_000_000, 75_000_000, 8_000_000, 270_000_000, 72_000_000]),
    "educat7 180 million aged 25+": ("educat7",
        [12_000_000, 60_000_000, 70_000_000, 15_000_000, 23_000_000],
        [10_500_000, 62_000_000, 68_000_000, 16_000_000, 23_500_000]),
    "educat7 with weights 1,000 times too large": ("educat7",
        [120_000_000_000, 600_000_000_000, 70_000_000_000, 150_000_000_000,
         230_000_000_000],
        [100_000_000, 600_000_000, 70_000_000, 150_000_000, 80_000_000]),
    "lstatus 1 billion aged 15+": ("lstatus",
        [550_000_000, 25_000_000, 425_000_000], [540_000_000, 30_000_000, 430_000_000]),
}


class TheWidthTests(unittest.TestCase):
    """Item 10 for any size of country (Added 2026-10-25, benchmark counts,
    fix round 2). Before, a table of a country with 10 million people or
    more, or with a row gap of 1 million or more, passed 99 columns."""

    def test_every_size_fits_the_plain_and_the_styled_card(self):
        for name, (variable, ours, ilo) in WIDE.items():
            for shares in (True, False):
                with self.subTest(case=name, shares=shares):
                    lines = sc.count_lines("! ", wide_counts(variable, ours, ilo,
                                                             shares=shares), variable)
                    widest = max(len(line) for line in lines)
                    # (C) The plain card adds the label column (11), and the
                    # styled card 2 more columns.
                    self.assertLessEqual(proposal_review.CARD_LABEL + widest,
                                         proposal_review.LINE_LIMIT)
                    self.assertLessEqual(proposal_review.CARD_LABEL + 2 + widest,
                                         proposal_review.LINE_LIMIT)
                    self.assertFalse(any("..." in line for line in lines))

    def test_whole_people_when_they_fit(self):
        # (W) 48 million employed and a gap of 1.2 million fit in whole people.
        variable, ours, ilo = WIDE["empstat 48 million employed"]
        lines = sc.count_lines("! ", wide_counts(variable, ours, ilo), variable)
        self.assertEqual(["paid", "employee", "1", "1", "30,000,000", "28,800,000",
                          "+1,200,000", "+4.2%"], lines[2].split())
        self.assertFalse(any("the table shows the counts" in line for line in lines))
        # (W) 1 billion aged 15+ fits in whole people.
        variable, ours, ilo = WIDE["lstatus 1 billion aged 15+"]
        lines = sc.count_lines("! ", wide_counts(variable, ours, ilo), variable)
        self.assertEqual(["total", "aged", "15+", "1,000,000,000", "1,000,000,000", "0",
                          "0.0%"], lines[1].split())

    def test_thousands_and_millions_when_people_do_not_fit(self):
        # (C) 180 million aged 25+ in whole people is 88 columns: the table
        # shows thousands, and one line says so. The gap % comes from the
        # whole counts (1,500,000 / 10,500,000 = 14.3%).
        variable, ours, ilo = WIDE["educat7 180 million aged 25+"]
        lines = sc.count_lines("! ", wide_counts(variable, ours, ilo), variable)
        self.assertEqual(["less", "than", "primary", "X,", "0", "1-2", "12,000", "10,500",
                          "+1,500", "+14.3%"], lines[2].split())
        text = " ".join(" ".join(lines).split())
        self.assertIn("the table shows the counts in thousands of people, because the "
                      "whole numbers do not fit the screen.", text)
        # The total lines keep the whole people.
        self.assertIn("same total: ours is within 0.1%", text)
        # (C) Weights 1,000 times too large: millions, and the gap % is
        # ">+999%" so that its column stays narrow.
        variable, ours, ilo = WIDE["educat7 with weights 1,000 times too large"]
        lines = sc.count_lines("! ", wide_counts(variable, ours, ilo), variable)
        self.assertEqual(["total", "aged", "25+", "1,170,000", "1,000", "+1,169,000",
                          ">+999%"], lines[1].split())
        self.assertIn("counts in millions of people", " ".join(" ".join(lines).split()))
        self.assertIn("(1,169,000,000,000 people)", " ".join(" ".join(lines).split()))

    def test_the_unit_rounds_half_away_from_zero(self):
        self.assertEqual([2, -2, 1, -1, 0, None], [
            sc._in_unit(1_500, 1_000), sc._in_unit(-1_500, 1_000),
            sc._in_unit(1_499, 1_000), sc._in_unit(-1_499, 1_000),
            sc._in_unit(499, 1_000), sc._in_unit(None, 1_000)])
        self.assertEqual(">+999%", sc._percent_text(999.95))
        self.assertEqual("+999.9%", sc._percent_text(999.94))


def flag_counts(rows, shares, *, ours_total=1_000_000, variable_rows=None):
    """A count record of lstatus with hand-made rows and shares."""
    return {"source": "ILOSTAT", "year": 2024, "ids": ["X_A"], "head": "people aged 15+",
            "total_label": "total aged 15+", "label_width": 30, "gap_width": 10,
            "total": {"ours": ours_total, "ilo": 1_000_000},
            "rows": [{"key": key, "label": key, "ours": ours, "ilo": published,
                      "small": False} for key, ours, published in rows],
            "shares": [{"key": key, "label": key, "flag": f"the {key}", "ours": ours,
                        "ilo": published} for key, ours, published in shares],
            "same_tail": True, "limit_flag": True, "shares_head": "rates",
            "people": "aged 15+", "group6": False, "group6_row": None}


class TheFlagTests(unittest.TestCase):
    """Item 3: the limit flag above 0.3 points and above 1%, and not at or
    below the limits. A count gap with a different total never flags."""

    def flag(self, counts):
        lines = sc.count_lines("! ", counts, "lstatus")
        found = [index for index, line in enumerate(lines) if line.startswith("! ")]
        if not found:
            return None
        text = [lines[found[0]][2:]]
        for line in lines[found[0] + 1:]:
            if not line.startswith("  "):
                break
            text.append(line.strip())
        return " ".join(text)

    def test_the_limits(self):
        # (W) At the limits: 1.0% and 0.3 points give no flag line.
        self.assertIsNone(self.flag(flag_counts(
            [("employed", 101_000, 100_000)], [("rate", 60.3, 60.0)])))
        # (C) Above them: 1.1% and 0.4 points flag.
        self.assertEqual("employed differs by 1.1% (limit 1%), the rate by 0.4 points "
                         "(limit 0.3).", self.flag(flag_counts(
                             [("employed", 101_100, 100_000)], [("rate", 60.4, 60.0)])))
        # The gap below the ILOSTAT value flags the same way, and one share alone
        # says "differs".
        self.assertEqual("the rate differs by 1.0 point (limit 0.3).", self.flag(
            flag_counts([("employed", 100_000, 100_000)], [("rate", 59.0, 60.0)])))
        self.assertEqual("employed differs by 2.0% (limit 1%).", self.flag(flag_counts(
            [("employed", 98_000, 100_000)], [("rate", 60.0, 60.0)])))

    def test_the_limits_use_the_gap_before_it_is_rounded(self):
        # Added (2026-10-25, benchmark counts, fix round 1). Before, a share gap
        # of 0.31 to 0.35 points and a count gap of 1.01% to 1.049% gave no flag.
        # (C) 0.31 points and 1.01% flag. One decimal reads as the limit, so the
        # flag gives 2 decimals.
        self.assertEqual("employed differs by 1.01% (limit 1%), the rate by 0.31 points "
                         "(limit 0.3).", self.flag(flag_counts(
                             [("employed", 101_010, 100_000)], [("rate", 60.31, 60.0)])))
        for ours, text in ((60.34, "0.34"), (60.349, "0.35"), (59.66, "0.34"),
                           (60.36, "0.4")):
            with self.subTest(ours=ours):
                self.assertEqual(f"the rate differs by {text} points (limit 0.3).",
                                 self.flag(flag_counts([("employed", 100_000, 100_000)],
                                                       [("rate", ours, 60.0)])))
        for ours, text in ((101_040, "1.04"), (101_049, "1.05"), (98_960, "1.04"),
                           (101_050, "1.1")):
            with self.subTest(ours=ours):
                self.assertEqual(f"employed differs by {text}% (limit 1%).",
                                 self.flag(flag_counts([("employed", ours, 100_000)],
                                                       [("rate", 60.0, 60.0)])))
        # (W) A gap that equals the limit in floating point does not flag.
        self.assertIsNone(self.flag(flag_counts(
            [("employed", 99_000, 100_000)], [("rate", 60.4, 60.1)])))
        self.assertIsNone(self.flag(flag_counts(
            [("employed", 100_999, 100_000)], [("rate", 60.29, 60.0)])))

    def test_a_different_total_never_flags_a_count(self):
        # (C) 5% on a total 2% away: no count in the flag; the share still flags.
        counts = flag_counts([("employed", 105_000, 100_000)], [("rate", 61.0, 60.0)],
                             ours_total=1_020_000)
        self.assertEqual("the rate differs by 1.0 point (limit 0.3).", self.flag(counts))
        counts["shares"][0]["ours"] = 60.0
        self.assertIsNone(self.flag(counts))

    def test_educat7_gets_no_limit_flag(self):
        counts = {**flag_counts([("primary", 200_000, 100_000)], [("rate", 90.0, 60.0)]),
                  "limit_flag": False, "note": "educat7"}
        lines = " ".join(sc.count_lines("! ", counts, "educat7"))
        # (C) No limit flag, and (W) the note of educat7 shows.
        self.assertNotIn("limit", lines)
        self.assertIn("educat7 7 also holds an incomplete university", lines)

    def test_group_6_is_named_only_when_other_is_flagged(self):
        base = flag_counts([("other", 600, 419_440)], [("other", 0.0, 23.0)])
        base.update(group6=True, group6_row="other")
        self.assertTrue(self.flag(base).endswith(sc.GROUP6.strip()))
        quiet = flag_counts([("wage", 103_000, 100_000), ("other", 1_000, 1_000)], [])
        quiet.update(group6=True, group6_row="other")
        # (C) other is not flagged: no sentence about group 6.
        self.assertNotIn("group 6", self.flag(quiet))


class TheSmallRowTests(CountCase):
    """Item 4: a row below MIN_SHARE_ROWS shows "-", and one line names it."""

    def test_29_people_is_a_dash_and_30_is_a_count(self):
        data = column([([1], 40, 46_015.0), ([2], 29, 3_197.5), ([3], 40, 25_165.0)])
        record = self.compute("lstatus", data)
        lines = sc.lines(Screen(), ilostat_part(record))
        row = next(line for line in lines if line.startswith("  unemployed"))
        # (C) 29 unemployed: no count, no gap and no gap %.
        self.assertEqual(["unemployed", "-", "146,968", "-", "-"], row.split())
        self.assertIn("fewer than 30 people: unemployed", lines)
        self.assertIsNone(record["counts"]["rows"][1]["ours"])
        # The total still counts them (1+2+3): 1,840,600 + 92,727.5 +
        # 1,006,600 = 2,939,927.5, rounded half to even.
        self.assertEqual(2_939_928, record["counts"]["total"]["ours"])
        # (W) 30 unemployed: the count shows, and no line names a row.
        data = column([([1], 40, 46_015.0), ([2], 30, 3_197.5), ([3], 40, 25_165.0)])
        lines = sc.lines(Screen(), ilostat_part(self.compute("lstatus", data)))
        row = next(line for line in lines if line.startswith("  unemployed"))
        self.assertEqual("95,925", row.split()[1])
        self.assertFalse(any(line.startswith("fewer than") for line in lines))


class TheEducationTests(CountCase):
    """Item 5: ISCED 5 absent is 0, ISCED 9 is "level not stated", and a
    blank educat7 is "no educat7"."""

    def test_the_rows_of_education(self):
        values, weights, ages = EDUCAT7
        data = (values + [None] * 35, weights + [100.0] * 35, ages + [40] * 35)
        # An invented level 9 of 12.5 thousand, and the published total 12.5
        # thousand higher (2,603,116).
        def ilo_row(code, value):
            return {"ref_area": "GEO", "source": "BA:13950",
                    "indicator": "POP_XWAP_SEX_AGE_EDU_NB", "sex": "SEX_T",
                    "classif1": "AGE_YTHADULT_YGE25", "classif2": code, "time": "2024",
                    "obs_value": value}

        nine = [ilo_row("EDU_ISCED11_9", "12.5"), ilo_row("EDU_ISCED11_TOTAL", "2603.116")]
        with tempfile.TemporaryDirectory() as folder, \
                contextlib.redirect_stdout(io.StringIO()):
            cache = benchmarks.build_cache(
                Path(folder), country="GEO", year=2024, consented=True,
                opener=ilo.Opener(wdi=WDI, extra={"POP_XWAP_SEX_AGE_EDU_NB_A": nine}))[
                    "cache"]
        record = self.compute("educat7", data, cache)
        lines = sc.lines(Screen(), ilostat_part(record))
        # (W) ISCED 5 is not published: the row 4-5 holds level 4 only.
        self.assertEqual(["4-5", "6", "505,000", "496,631", "+8,369", "+1.7%"],
                         next(line for line in lines if "post-secondary" in line).split()[3:])
        # (W) The invented ISCED 9 row, with no ours, inside the published total.
        # The columns: 32, 5, 8, 10, 14, 9 and 8 wide. The column "ours" is 1
        # column narrower than in the mockup (11), so that the line fits the
        # styled screen (TheWidthTests).
        self.assertEqual(f"{'  level not stated':<32}{'9':>5}{'':>8}{'-':>10}{'12,500':>14}"
                         f"{'-':>9}{'-':>8}",
                         next(line for line in lines if "level not stated" in line))
        # The level not stated stays in the published total, so ours differs
        # from it by 12,716 people (0.49%): a different total.
        self.assertEqual(f"{'total aged 25+':<32}{'':>13}{'2,590,400':>10}{'2,603,116':>14}"
                         f"{'-12,716':>9}{'-0.5%':>8}", lines[2])
        text = " ".join(" ".join(lines).split())
        self.assertIn("different total: ours differs from the ILO total by 0.49% (12,716 "
                      "people)", text)
        # The shares leave the level not stated out, as before: 99.6 and 93.5.
        self.assertIn("at least completed primary 99.6 99.6 0.0", text)
        # (W) 35 people with a blank educat7 (weight 100): their own row, not
        # in the total of ours.
        self.assertEqual(f"{'  no educat7':<32}{'':>5}{'':>8}{'3,500':>10}{'-':>14}"
                         f"{'-':>9}{'-':>8}",
                         next(line for line in lines if line.startswith("  no educat7")))
        self.assertIn("no educat7: the people aged 25+ with a blank educat7. This row is "
                      "not in the total of ours.", text)
        self.assertEqual(2_590_400, record["counts"]["total"]["ours"])
        # (C) Without blank people there is no such row.
        lines = sc.lines(Screen(), ilostat_part(self.compute("educat7")))
        self.assertFalse(any("no educat7" in line for line in lines))
        self.assertFalse(any("level not stated" in line for line in lines))


class TheShareTests(CountCase):
    """Item 6: the shares from the counts equal card_share for every measure
    key."""

    def test_every_measure_key(self):
        rng = random.Random(20261025)
        for variable, codes in (("lstatus", [1, 2, 3]), ("educat7", [1, 2, 3, 4, 5, 6, 7]),
                                ("empstat", [1, 2, 3, 4, 5])):
            compared = 0
            for _round in range(25):
                size = rng.randint(60, 200)
                values = [rng.choice(codes + [None]) for _ in range(size)]
                weights = [rng.choice([0.0, rng.uniform(0.1, 5000.0)]) for _ in range(size)]
                ages = [rng.randint(10, 80) for _ in range(size)]
                store = Store(weight=weights, age=ages)
                record = self.compute(variable, (values, weights, ages))
                group = next((item for item in record["groups"]
                              if item["source"] == "ILOSTAT"), None)
                if group is None or record.get("ours_note"):
                    continue
                for row in group["rows"]:
                    spec = dict(next(spec for key, _label, spec in
                                     shortlist.measure_rows(variable) if key == row["key"]))
                    share, _refusal = bt.card_share(store, lambda v=values: v, variable,
                                                    {**spec, "sex": "all"})
                    with self.subTest(variable=variable, key=row["key"]):
                        self.assertEqual(share["percent"], row["ours"])
                    compared += 1
            # (W) Most rounds have 30 people or more, so the test compares.
            self.assertGreater(compared, 25)

    def test_card_count_has_the_refusals_of_card_share(self):
        values, weights, ages = LSTATUS
        spec = {"codes": [1], "among": None, "age_min": 15, "sex": "all"}
        for store, bad in ((Store(age=ages), spec),
                           (Store(weight=weights, age=ages), {**spec, "codes": []}),
                           (Store(weight=weights[:10], age=ages[:10]), spec),
                           (Store(weight=weights, age=ages), {**spec, "age_min": 200})):
            # (C) The same refusal, word for word.
            self.assertEqual(bt.card_share(store, lambda: values, "lstatus", bad)[1],
                             bt.card_count(store, lambda: values, "lstatus", bad)[1])
            self.assertIsNone(bt.card_count(store, lambda: values, "lstatus", bad)[0])
        # (W) A good spec gives the count: 40 x 46,015.
        found, refusal = bt.card_count(Store(weight=weights, age=ages), lambda: values,
                                       "lstatus", spec)
        self.assertIsNone(refusal)
        self.assertEqual((1_840_600, 40), (found["people"], found["rows"]))


class TheOldCacheTests(CountCase):
    """Item 8: an older cache with no count series does not crash, shows the
    present rule, and the next run offers the fetch again."""

    OLD = {"year": 2024, "sources": {"wdi": {"values": {"SP.POP.TOTL": 3.0}}},
           shortlist.BLOCK: {"urls": [], "series": {
               "WDI SL.UEM.TOTL.ZS": {"status": "found", "year": 2024, "rows": {
                   "unemployment_rate": {"value": 8.0, "year": 2024}}},
               "ILOSTAT UNE_DEAP_SEX_AGE_RT_A": {"status": "found", "year": 2024, "rows": {
                   "unemployment_rate": {"value": 7.5, "year": 2024}}},
               "ILOSTAT EMP_DWAP_SEX_AGE_RT_A": {"status": "found", "year": 2024, "rows": {
                   "employment_to_population": {"value": 61.2, "year": 2024}}},
               "ILOSTAT EAP_DWAP_SEX_AGE_RT_A": {"status": "found", "year": 2024, "rows": {
                   "labor_force_participation": {"value": 66.2, "year": 2024}}},
               "ILOSTAT POP_XWAP_SEX_AGE_EDU_NB_A": {"status": "found", "year": 2024,
                                                     "rows": {"at_least_3": {
                                                         "value": 99.6, "year": 2024}}}}}}

    def test_the_card_of_an_old_cache(self):
        record = self.compute("lstatus", cache=json.loads(json.dumps(self.OLD)))
        # (W) The present rule: the rates of the cache, with the present gaps.
        ilostat = next(item for item in record["groups"] if item["source"] == "ILOSTAT")
        self.assertEqual(["UNE_DEAP_SEX_AGE_RT_A", "EMP_DWAP_SEX_AGE_RT_A",
                          "EAP_DWAP_SEX_AGE_RT_A"], ilostat["ids"])
        self.assertEqual([7.5, 61.2, 66.2], [row["published"] for row in ilostat["rows"]])
        self.assertNotIn("counts", record)
        lines = sc.lines(Screen(), record)
        text = " ".join(" ".join(lines).split())
        # (C) No permanent "no value" for the count series; one line says that
        # the next run asks the fetch question again.
        self.assertNotIn("EMP_TEMP_SEX_AGE_NB_A", text)
        self.assertIn(" ".join(sc.COUNTS_DUE.split()), text)
        self.assertTrue(lines[-1].startswith("ours: "))
        record = self.compute("educat7", cache=json.loads(json.dumps(self.OLD)))
        self.assertEqual([99.6, None], [row["published"] for group in record["groups"]
                                  if group["source"] == "ILOSTAT" for row in group["rows"]])
        self.assertTrue(record["counts_due"])

    def test_the_next_run_offers_the_fetch_again(self):
        survey = Path(self._tmp.name)
        path = benchmarks.cache_path(survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.OLD), encoding="utf-8")
        # (C) The old cache asks the fetch question.
        self.assertTrue(bt.needs_fetch(survey))
        # (W) After the fetch of the counts it asks nothing.
        with contextlib.redirect_stdout(io.StringIO()):
            benchmarks.build_cache(survey, country="GEO", year=2024, consented=True,
                                   opener=ilo.Opener(wdi=WDI))
        self.assertFalse(bt.needs_fetch(survey))


# The WDI table of lstatus that the code of before (integrate/2026-10-25 at
# d8ae12fe) draws for the same WDI rows and the same ILOSTAT labels.
WDI_LINES = ["aged 15+                     ours   WDI 2024    gap",
             "unemployment rate             6.5        8.0   -1.5",
             "employment to population     61.9       60.0    1.9",
             "source  WDI SL.UEM.TOTL.ZS, SL.EMP.TOTL.SP.ZS"]


class TheCardTests(CountCase):
    """Item 9 and the card: the count table comes first, then the WDI table
    of before; the cards of the other variables do not change."""

    def card(self, variable, *, styled=False, data=None):
        folder = Path(self._tmp.name) / "Work" / "harmonization"
        root = folder / "variables" / variable / "attempts" / "a1"
        root.mkdir(parents=True)
        (root / "result.json").write_text(json.dumps({"result_revision": "r1"}),
                                          encoding="utf-8")
        (folder / benchmarks.CACHE_NAME).write_text(json.dumps(fixture_cache()),
                                                    encoding="utf-8")
        values, weights, ages = data or DATA[variable]
        bt.register(bt.RunContext(survey=folder, folder=folder, country="GEO", year=2024,
                                  lookups=True, opener=None,
                                  store=Store(weight=weights, age=ages)))
        with mock.patch.object(bt, "card_values", lambda *_a, **_k: (lambda: list(values))), \
                mock.patch.object(section_session.readiness_chat, "build_runner",
                                  side_effect=no_runner):
            self.assertTrue(sc.refresh(Path(self._tmp.name), None, root, section="LBR",
                                       column_loader=None))
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        if styled:
            screen.styled = True
            screen.glyph_set = "unicode"
            screen.marks = theme.GLYPH_SETS["unicode"]
        proposal_review._compare_block(screen, root, variable)
        return [ANSI.sub("", line) for line in lines]

    def test_the_lstatus_card(self):
        lines = self.card("lstatus")
        label = " " * proposal_review.CARD_LABEL
        block = LSTATUS_BLOCK.splitlines()
        # (W) The count table and its lines first, as in the mockup. The plain
        # screen writes "flag" for the mark.
        self.assertEqual(block[0], lines[1])
        self.assertEqual([line.rstrip() for line in block[1:16]],
                         [line.rstrip() for line in lines[2:17]])
        self.assertTrue(lines[17].startswith(
            label + "flag employed differs by 1.1% and unemployed by 13.0% (limit 1%), the "))
        # (W) Then one blank line and the WDI table of before, unchanged.
        self.assertEqual(label.rstrip(), lines[19].rstrip())
        self.assertEqual([label + line for line in WDI_LINES], lines[20:24])
        self.assertEqual(label + "ours: the result of this card with the approved weight, "
                         "aged 15+", lines[-1])
        for line in lines:
            self.assertLessEqual(len(line), proposal_review.LINE_LIMIT)
            self.assertNotIn("...", line)

    def test_every_line_fits_the_styled_screen(self):
        # Added (2026-10-25, benchmark counts, fix round 1). The styled screen
        # puts 2 columns before each line of the card. Before, the educat7 and
        # empstat tables were 100 columns there.
        for variable in BLOCKS:
            with self.subTest(variable=variable):
                bt.clear()
                self._tmp.cleanup()
                self._tmp = tempfile.TemporaryDirectory()
                self.addCleanup(self._tmp.cleanup)
                lines = self.card(variable, styled=True)
                self.assertTrue(any("ILOSTAT 2024" in line for line in lines))
                # (C) No line passes LINE_LIMIT, and (W) the widest table line
                # uses the whole width when the table needs it.
                widest = max(len(line) for line in lines)
                self.assertLessEqual(widest, proposal_review.LINE_LIMIT)
                if variable != "lstatus":
                    self.assertEqual(proposal_review.LINE_LIMIT, widest)
                for line in lines:
                    self.assertNotIn("...", line)

    def test_a_large_country_fits_the_styled_screen(self):
        # Added (2026-10-25, benchmark counts, fix round 2). Invented weights
        # give 48.2 million employed and 182.5 million aged 25+ against the
        # GEO values of ILOSTAT. (C) No line of the styled card passes
        # LINE_LIMIT.
        large = {"empstat": column([([1], 40, 750_000.0), ([2], 40, 50_000.0),
                                    ([3], 40, 37_500.0), ([4], 40, 325_000.0),
                                    ([5], 40, 42_500.0)]),
                 "educat7": column([([1, 2], 40, 300_000.0), ([3, 4], 40, 1_500_000.0),
                                    ([5], 40, 1_750_000.0), ([6], 40, 375_000.0),
                                    ([7], 40, 637_500.0)])}
        for variable, data in large.items():
            with self.subTest(variable=variable):
                bt.clear()
                self._tmp.cleanup()
                self._tmp = tempfile.TemporaryDirectory()
                self.addCleanup(self._tmp.cleanup)
                lines = self.card(variable, styled=True, data=data)
                self.assertTrue(any("ILOSTAT 2024" in line for line in lines))
                self.assertLessEqual(max(len(line) for line in lines),
                                     proposal_review.LINE_LIMIT)
                self.assertFalse(any("..." in line for line in lines))

    def test_the_other_variables_have_no_count_table(self):
        # (C) Only the three variables of the scope have a count table.
        self.assertEqual({"lstatus", "educat7", "empstat"}, set(shortlist.COUNT_TABLES))
        values = [1] * 26 + [0] * 14
        found = bt.register(bt.RunContext(
            survey=Path(self._tmp.name), folder=Path(self._tmp.name), country="GEO",
            year=2024, lookups=True, opener=None,
            store=Store(weight=[2.0] * 26 + [1.0] * 14)))
        cache = fixture_cache()
        cache[shortlist.BLOCK]["series"]["WDI SP.URB.TOTL.IN.ZS"] = {
            "status": "found", "year": 2024, "rows": {"urban": {"value": 58.0, "year": 2024}}}
        record = sc.compute(found, cache, "urban", lambda: values)
        # (W) The urban card of before: one WDI row, 52 of 66 = 78.8.
        self.assertNotIn("counts", record)
        self.assertNotIn("counts_due", record)
        self.assertEqual(["stored series, computed by code (no tokens)",
                          "share of the population    ours   WDI 2024    gap",
                          "1 Urban                    78.8       58.0   20.8",
                          "source  WDI SP.URB.TOTL.IN.ZS",
                          "ours: the result of this card with the approved weight, all ages"],
                         sc.lines(Screen(), record))


if __name__ == "__main__":
    unittest.main()
