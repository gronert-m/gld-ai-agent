"""Tests of the comparison on request (benchmark_tools, card_conversation,
benchmark_compare and the COMPARE block).

Added (2026-10-03, compare). Owner, 2026-10-03: "Yes, we need that, not just
for ILOSTAT, but also for WDI and the official report. so i can ask it, can
you compare our estimates with the official report or ILOSTAT? If not
vailable taht year, it uses the nearest year by default but flags it". His
earlier rules stay: "it should just do what i told it to do", at most 3
lookups, and "show me the numbers".

Every survey, person, weight, age, code, share, page, quote and published
value in here is invented. Every web answer comes from a fake opener in the
real response shape (measured on 2026-10-03), and the module refuses a
network socket, so no test touches the network. No model call happens: the
runners are scripted. (C) marks a test that a check stops a fault, (W) a
test that correct work gets through.

CHANGED (2026-10-08, no word triggers). Owner, 2026-10-08: "Agree let th
emodel judge by meaning not word rules. please no word triggers...". Every
message of [s] gets the comparison tools and the document tools, and the
token question comes at the first comparison tool that the agent calls in a
message. asks_compare, compare_only, NOT_ASKED, NOT_ASKED_COMPARE,
COMPARE_ONLY and the ``compare`` parameter of review_attempt are gone. Each
changed test says what it asserted before.
"""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
import re
import socket
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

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
import stored_compare  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
import theme  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a comparison test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


# ---------------------------------------------------------------------------
# the fakes
# ---------------------------------------------------------------------------

LABELS = {
    "SEX_T": "Total", "SEX_M": "Male", "SEX_F": "Female",
    "AGE_YTHADULT_YGE15": "Age (Youth, adults): 15+",
    "AGE_YTHADULT_YGE25": "Age (Youth, adults): 25+",
    "EDU_ISCED11_TOTAL": "Education (ISCED-11): Total",
    "EDU_ISCED11_2": "Education (ISCED-11): 2. Lower secondary education",
    "EDU_ISCED11_3": "Education (ISCED-11): 3. Upper secondary education",
    "EDU_ISCED11_6": "Education (ISCED-11): 6. Bachelor's or equivalent level",
}
TITLES = {"UNE_DEAP_SEX_AGE_RT_A": "Unemployment rate by sex and age (%)",
          "POP_XWAP_SEX_AGE_EDU_NB_A": ("Working-age population by sex, age and "
                                        "education (thousands)")}


def both_body(series: str, rows) -> str:
    """An ILOSTAT answer of the form "both". Each row is (sex, classif1,
    classif2 or None, year, value, source label)."""
    edu = any(row[2] for row in rows)
    head = ['"ref_area"', '"source"', '"source.label"', '"indicator"',
            '"indicator.label"', '"sex"', '"sex.label"', '"classif1"', '"classif1.label"']
    if edu:
        head += ['"classif2"', '"classif2.label"']
    head += ['"time"', '"obs_value"', '"note_source.label"']
    lines = [",".join(head)]
    for sex, age, level, year, value, source in rows:
        cells = ['"TST"', '"BA:1"', f'"{source}"', f'"{series[:-2]}"',
                 f'"{TITLES[series]}"', f'"{sex}"', f'"{LABELS[sex]}"', f'"{age}"',
                 f'"{LABELS[age]}"']
        if edu:
            cells += [f'"{level}"', f'"{LABELS[level]}"']
        cells += [f'"{year}"', str(value), '""']
        lines.append(",".join(cells))
    return "﻿" + "\n".join(lines) + "\n"


TOC = ("﻿" + '"id","indicator","indicator.label","freq","freq.label","rep_var",'
       '"rep_var.label","classification","classif.labels","data.start","data.end",'
       '"last.update","n.records","n.records.all","n.ref_area","with.region",'
       '"subject","subject.label","database","database.label"\n'
       + "\n".join(f'"{sid}","{sid[:-2]}","{title}","A","Annual","r","r","c",'
                   f'"{labels}",1970,2025,"x",1,1,190,,"s","s","d","d"'
                   for sid, title, labels in (
                       ("UNE_DEAP_SEX_AGE_RT_A", TITLES["UNE_DEAP_SEX_AGE_RT_A"],
                        "sex, age"),
                       ("POP_XWAP_SEX_AGE_EDU_NB_A",
                        TITLES["POP_XWAP_SEX_AGE_EDU_NB_A"], "sex, age, education"),
                       ("EAP_DWAP_SEX_AGE_RT_A",
                        "Labour force participation rate by sex and age (%)",
                        "sex, age"))) + "\n")


def wdi_body(rows) -> str:
    return json.dumps([{"page": 1, "pages": 1, "per_page": 1000, "total": len(rows)},
                       [{"indicator": {"id": ind}, "date": str(year), "value": value}
                        for ind, year, value in rows]])


class Opener:
    """The fake web. ``ilostat`` maps a series id to its rows of both_body;
    the opener filters them by the codes of the URL, as the API does.
    ``wdi`` maps a WDI id to its (year, value) rows."""

    def __init__(self, *, ilostat=None, wdi=None):
        self.ilostat = dict(ilostat or {})
        self.wdi = dict(wdi or {})
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        if url == benchmarks.ILOSTAT_TOC_URL:
            return TOC
        if "api.worldbank.org" in url:
            asked = url.split("/indicator/", 1)[1].split("?", 1)[0].split(";")
            return wdi_body([(ind, year, value) for ind in asked
                             for year, value in self.wdi.get(ind, [])])
        if "rplumber.ilo.org/data/indicator/" in url:
            query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
            series = query["id"]
            rows = [row for row in self.ilostat.get(series, [])
                    if all(query.get(name) in (None, row[index])
                           for name, index in (("sex", 0), ("classif1", 1),
                                               ("classif2", 2)))]
            return both_body(series, rows)
        raise AssertionError(f"unexpected URL: {url}")


def no_web(url):
    raise AssertionError(f"a web call was made: {url}")


class Store:
    """The approved columns of a run."""

    def __init__(self, **columns):
        self.columns = columns

    def __contains__(self, name):
        return name in self.columns

    def column(self, name):
        return self.columns.get(name)


class Documents:
    """A document list with one official report, or none."""

    def __init__(self, report: bool):
        self.facts = ({"document_id": "technical-report", "folder": "Technical",
                       "file": "TST_2024_LFS_AR-Main.pdf"},) if report else ()


class Pages:
    """The page texts of the documents of a session."""

    def __init__(self, pages=None):
        self.pages = dict(pages or {})

    def page_text(self, document, page):
        return self.pages.get((document, page))


TABLE = "Table 3.1 Unemployment rate of persons aged 15 and over: 10.2 percent"
# 44 invented people: 24 employed (weight 2), 6 unemployed (weight 1), 10 out
# of the labour force (weight 1), all aged 30, and 4 children aged 10 with no
# labour status. Half of each group is male.
LSTATUS = [1] * 24 + [2] * 6 + [3] * 10 + [None] * 4
WEIGHT = [2.0] * 24 + [1.0] * 16 + [1.0] * 4
AGE = [30] * 40 + [10] * 4
MALE = [index % 2 for index in range(44)]
UNEMPLOYED = round(100 * 6 / (24 * 2 + 6), 1)
UNE = "UNE_DEAP_SEX_AGE_RT_A"
UNE_FILTERS = {"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE15"}
OURS = {"codes": [2], "among": [1, 2], "age_min": 15}


class Glyphs:
    """A screen with the unicode glyphs and no color."""

    marks = theme.GLYPH_SETS["unicode"]

    @staticmethod
    def c(_color, text):
        return text


def screen_lines(root, variable="lstatus") -> list[str]:
    return bt.card_lines(plan_page.Screen(say=lambda _line: None), root, variable)


class CardCase(unittest.TestCase):
    """A session of one invented lstatus card (brief items 2 to 5)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name) / "Work" / "harmonization"
        self.card = self.folder / "variables" / "lstatus" / "attempts" / "a1"
        self.card.mkdir(parents=True)
        bt.clear()
        self.addCleanup(bt.clear)
        self.column = list(LSTATUS)

    def tools(self, *, opener=no_web, lookups=True, report=False, pages=None,
              store=None):
        found = bt.register(bt.RunContext(
            survey=Path(self._tmp.name), folder=self.folder, country="TST",
            year=2024, lookups=lookups, opener=opener,
            store=Store(weight=WEIGHT, age=AGE) if store is None else store))
        card = bt.CardBinding(root=self.card, variable="lstatus",
                              values=lambda: list(self.column))
        return bt.SessionBenchmarks(found, variables=("lstatus",),
                                    documents=Documents(report),
                                    questionnaire_tools=Pages(pages), card=card,
                                    output_root=self.folder)

    @staticmethod
    def call(tools, name, **arguments):
        reply, key = tools.dispatch(name, arguments)
        return json.loads(reply), key

    def lookup(self, tools, indicator=UNE, **options):
        return self.call(tools, bt.LOOKUP_TOOL, variable="lstatus",
                         indicator=indicator, **options)

    def record(self, tools, **arguments):
        base = {"variable": "lstatus", "source": "ILOSTAT", "indicator": UNE,
                "filters": UNE_FILTERS, "ours": OURS,
                "pairing": "ILOSTAT unemployment rate 15+ vs ours lstatus 2 among 1, 2"}
        return self.call(tools, bt.RECORD_TOOL, **{**base, **arguments})


UNE_2023 = Opener(ilostat={UNE: [("SEX_T", "AGE_YTHADULT_YGE15", None, 2023, 9.5,
                                  "LFS - Labour Force Survey"),
                                 ("SEX_M", "AGE_YTHADULT_YGE15", None, 2023, 8.0,
                                  "LFS - Labour Force Survey")]})


def opener_of(template: Opener) -> Opener:
    return Opener(ilostat=template.ilostat, wdi=template.wdi)


class TheToolOfferTests(CardCase):
    def test_a_card_session_offers_the_comparison_tools(self):
        # (W) The approved weight and the lookups: the five tools.
        names = [tool["name"] for tool in self.tools().schemas()]
        self.assertEqual([bt.LOOKUP_TOOL, bt.SEARCH_ILOSTAT_TOOL, bt.SEARCH_WDI_TOOL,
                          bt.SHARES_TOOL, bt.RECORD_TOOL], names)
        record = next(tool for tool in self.tools().schemas()
                      if tool["name"] == bt.RECORD_TOOL)
        self.assertIn("No official report is in Doc.", record["description"])
        self.assertIn("A comparison never changes the proposal.", record["description"])
        # (C) No approved weight: no share and no row.
        names = [tool["name"] for tool in self.tools(store=Store(age=AGE)).schemas()]
        self.assertEqual([bt.LOOKUP_TOOL, bt.SEARCH_ILOSTAT_TOOL, bt.SEARCH_WDI_TOOL],
                         names)
        # (C) No lookups and no report: no tool at all.
        self.assertEqual([], self.tools(lookups=False).schemas())
        # (W) No lookups but a listed report: the share and the row only.
        names = [tool["name"] for tool in self.tools(lookups=False, report=True).schemas()]
        self.assertEqual([bt.SHARES_TOOL, bt.RECORD_TOOL], names)
        # (C) A session of one card never offers compare_with_report.
        self.assertNotIn(bt.REPORT_TOOL, names)

    def test_no_word_of_a_comparison_request(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_the_words_of_a_comparison_request. It asserted asks_compare and
        # compare_only for four comparison messages, three messages that
        # named a source and seven plain messages. Both functions and
        # COMPARE_WORDS are gone. (C) The names are gone. (W) asks_report
        # stays for the direct call benchmark_compare.compare_card.
        for name in ("asks_compare", "compare_only", "COMPARE_WORDS", "_STRONG",
                     "_SOURCE"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(bt, name))
        self.assertTrue(bt.asks_report("compare with the official report"))
        self.assertFalse(bt.asks_report("compare with ILOSTAT"))

    def test_a_named_source_comes_first_in_a_card_session(self):
        # Owner: "it should just do what i told it to do". (W) In a session of
        # one educat7 card with a listed report, a WDI education value is not
        # sent to the report first.
        found = bt.register(bt.RunContext(
            survey=Path(self._tmp.name), folder=self.folder, country="TST",
            year=2024, lookups=True,
            opener=Opener(wdi={"SE.SEC.CUAT.UP.ZS": [(2024, 61.0)]}),
            store=Store(weight=WEIGHT, age=AGE)))
        card = bt.CardBinding(root=self.card, variable="educat7",
                              values=lambda: list(self.column))
        profiles = Profiles()
        tools = bt.SessionBenchmarks(found, variables=("educat7",),
                                     documents=Documents(True), card=card,
                                     column_loader=lambda: {}, profiles=profiles,
                                     questionnaire_tools=Pages(), output_root=self.folder)
        reply, _key = self.call(tools, bt.LOOKUP_TOOL, variable="educat7",
                                indicator="SE.SEC.CUAT.UP.ZS")
        self.assertEqual(("found", 61.0), (reply["status"], reply["value"]))
        # (C) The fill keeps the order rule: the report comes first.
        fill = bt.SessionBenchmarks(found, variables=("educat7",),
                                    documents=Documents(True), column_loader=lambda: {},
                                    profiles=profiles, questionnaire_tools=Pages())
        reply, _key = self.call(fill, bt.LOOKUP_TOOL, variable="educat7",
                                indicator="SE.SEC.CUAT.UP.ZS")
        self.assertEqual("refused", reply["status"])
        self.assertIn("Look in the official report first", reply["reason"])

    def test_the_prompt_passages_show_only_with_their_tools(self):
        # CHANGED (2026-10-05, option B): the lstatus specialist prompt is
        # gone, so the loop checks the fill prompt only. lstatus is in the
        # normal LS fill. The owner asked to "move lstatus onto the normal LS
        # fill with the coming routes".
        fill = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        talk = card_conversation.TALK_PROMPT.read_text(encoding="utf-8")
        search = [{"name": bt.SEARCH_ILOSTAT_TOOL}, {"name": bt.SEARCH_WDI_TOOL}]
        for text in (fill,):
            with self.subTest(prompt=text[:40]):
                self.assertIn("Use `search_ilostat` or `search_wdi`",
                              section_session.prompt_for_tools(text, search))
                self.assertNotIn("search_ilostat", section_session.prompt_for_tools(text, []))
        shown = section_session.prompt_for_tools(talk, [{"name": bt.RECORD_TOOL}])
        self.assertIn("Record one row with `record_comparison`", shown)
        self.assertIn("A comparison never changes the proposal", shown)
        bare = section_session.prompt_for_tools(talk, [])
        for name in bt.TOOL_NAMES:
            self.assertNotIn(name, bare)
        self.assertNotIn("\n\n\n", bare)


class Profiles:
    """The categorical profiles of a fill with one enumerated column."""

    names = ("EduLevel",)
    _categories = {"EduLevel": {"status": "enumerated"}}


class TheOursTests(CardCase):
    def test_ours_comes_from_code(self):
        tools = self.tools(opener=opener_of(UNE_2023))
        reply, key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", **OURS)
        # (W) The weighted share: 6 of weight 1 among 24 of weight 2 and 6.
        self.assertEqual(("computed", UNEMPLOYED), (reply["status"], reply["percent"]))
        self.assertNotEqual(round(100 * 6 / 30, 1), reply["percent"])
        self.assertEqual("lstatus 2 among 1, 2, aged 15+, both sexes", reply["ours"])
        self.assertIsNotNone(key)
        self.lookup(tools, filters=UNE_FILTERS)
        # (C) A typed ours is refused in each form.
        for ours in (11.1, "11.1", {**OURS, "percent": 11.1}):
            with self.subTest(ours=ours):
                reply, key = self.record(tools, ours=ours)
                self.assertEqual(("refused", bt.TYPED_OURS), (reply["status"],
                                                              reply["reason"]))
                self.assertIsNone(key)
        reply, key = self.record(tools, ours_percent=11.1)
        self.assertEqual(("refused", bt.TYPED_OURS), (reply["status"], reply["reason"]))
        self.assertIsNone(bt.read_record(self.card))
        # (W) The row: code fills ours and the gap.
        reply, key = self.record(tools)
        self.assertEqual("recorded", reply["status"])
        self.assertEqual((UNEMPLOYED, 9.5, round(UNEMPLOYED - 9.5, 1)),
                         (reply["row"]["ours"], reply["row"]["published"],
                          reply["row"]["gap"]))
        row = bt.read_record(self.card)["rows"][0]
        self.assertEqual(UNEMPLOYED, row["ours"])

    def test_the_guard_of_30(self):
        tools = self.tools()
        # (C) Unemployed among unemployed: 6 people.
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", codes=[2],
                                among=[2])
        self.assertIn("fewer than 30 people", reply["reason"])
        # (W) Exactly 30 people (24 + 6) pass.
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", **OURS)
        self.assertEqual("computed", reply["status"])
        # (C) 29 people are refused.
        self.column[23] = None
        reply, _key = self.call(self.tools(), bt.SHARES_TOOL, variable="lstatus", **OURS)
        self.assertIn("fewer than 30 people", reply["reason"])

    def test_the_age_group_and_the_sex(self):
        tools = self.tools()
        # (W) Every code of lstatus that is not blank, aged 15 and over: 10 of
        # 64. The 4 children are out because their lstatus is blank, so this
        # line alone does not test the age group. The end of the test does.
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", codes=[3],
                                among=None, age_min=15)
        self.assertEqual(round(100 * 10 / 64, 1), reply["percent"])
        # (C) A sex needs the approved male.
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus",
                                sex="female", **OURS)
        self.assertEqual("male has no approval in this run, so ours cannot use it.",
                         reply["reason"])
        # (C) An age group needs the approved age.
        tools = self.tools(store=Store(weight=WEIGHT))
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", **OURS)
        self.assertIn("age has no approval", reply["reason"])
        # (W) With male, 30 people are not enough for one sex (15 each).
        tools = self.tools(store=Store(weight=WEIGHT, age=AGE, male=MALE))
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus",
                                sex="male", **OURS)
        self.assertIn("fewer than 30 people", reply["reason"])
        # (C) A code that is not in among is refused.
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", codes=[3],
                                among=[1, 2])
        self.assertIn("must also be a code of among", reply["reason"])
        # Added (2026-10-03, compare fix): the verifier made ours count the
        # blank codes when among is null, and made ours ignore age_min. No
        # test failed. (C) With no age group, among null still leaves out the
        # 4 children with a blank lstatus: 10 of 64, not 10 of 68.
        tools = self.tools()
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", codes=[3],
                                among=None)
        self.assertEqual(("computed", round(100 * 10 / 64, 1)),
                         (reply["status"], reply["percent"]))
        # The age group: here the result gives the 4 children (aged 10) the
        # invented code 3, so only age_min can take them out. (W) With no age
        # group they count: 14 of 68. (C) Aged 15 and over they do not: 10
        # of 64.
        self.column[40:] = [3] * 4
        tools = self.tools()
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", codes=[3],
                                among=None)
        self.assertEqual(round(100 * 14 / 68, 1), reply["percent"])
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", codes=[3],
                                among=None, age_min=15)
        self.assertEqual(("computed", round(100 * 10 / 64, 1)),
                         (reply["status"], reply["percent"]))
        self.assertEqual("lstatus 3 among every code, aged 15+, both sexes", reply["ours"])

    def test_one_sex_counts_its_own_people(self):
        # Added (2026-10-03, compare fix): the verifier swapped male and
        # female in ours, and no test failed. 80 invented people aged 30 with
        # weight 1: 40 men (36 employed, 4 unemployed) and 40 women (30
        # employed, 10 unemployed).
        self.column = [1] * 36 + [2] * 4 + [1] * 30 + [2] * 10
        tools = self.tools(store=Store(weight=[1.0] * 80, age=[30] * 80,
                                       male=[1] * 40 + [0] * 40))
        for sex, percent, words in (("male", 10.0, "men"), ("female", 25.0, "women"),
                                    ("all", 17.5, "both sexes")):
            with self.subTest(sex=sex):
                reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus",
                                        sex=sex, **OURS)
                self.assertEqual(("computed", percent), (reply["status"], reply["percent"]))
                self.assertEqual(f"lstatus 2 among 1, 2, aged 15+, {words}", reply["ours"])
        # (W) The row of one sex gets the share of that sex.
        tools = self.tools(opener=opener_of(UNE_2023),
                           store=Store(weight=[1.0] * 80, age=[30] * 80,
                                       male=[1] * 40 + [0] * 40))
        filters = {"sex": "SEX_M", "classif1": "AGE_YTHADULT_YGE15"}
        self.lookup(tools, filters=filters)
        reply, _key = self.record(tools, filters=filters, ours={**OURS, "sex": "male"},
                                  pairing="ILOSTAT male unemployment rate 15+ vs ours")
        self.assertEqual(("recorded", 10.0, 8.0), (reply["status"], reply["row"]["ours"],
                                                   reply["row"]["published"]))

    def test_a_person_with_weight_0_does_not_count(self):
        # Added (2026-10-03, compare fix): the verifier made ours count the
        # people with weight 0, and no test failed. A weight of 0 adds
        # nothing to the share, so the guard of 30 shows the fault. (C) The
        # 24th employed person gets weight 0: 29 people with a weight are
        # left, and code refuses.
        weight = list(WEIGHT)
        weight[23] = 0.0
        tools = self.tools(store=Store(weight=weight, age=AGE))
        reply, key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", **OURS)
        self.assertEqual("refused", reply["status"])
        self.assertIn("fewer than 30 people", reply["reason"])
        self.assertIsNone(key)
        # (W) With a weight of 0.5, the same person counts: 30 people.
        weight[23] = 0.5
        tools = self.tools(store=Store(weight=weight, age=AGE))
        reply, _key = self.call(tools, bt.SHARES_TOOL, variable="lstatus", **OURS)
        self.assertEqual(("computed", round(100 * 6 / (23 * 2 + 0.5 + 6), 1)),
                         (reply["status"], reply["percent"]))


class TheRowTests(CardCase):
    def test_a_row_needs_its_lookup(self):
        tools = self.tools(opener=opener_of(UNE_2023))
        # (C) No lookup in this session: refused, and no web call.
        reply, key = self.record(tools)
        self.assertEqual("refused", reply["status"])
        self.assertIn("Look up UNE_DEAP_SEX_AGE_RT_A (classif1=AGE_YTHADULT_YGE15;"
                      "sex=SEX_T) with lookup_benchmark", reply["reason"])
        self.assertIsNone(key)
        # (W) The lookup with filters picks the row of SEX_T.
        found, _key = self.lookup(tools, filters=UNE_FILTERS)
        self.assertEqual(("found", 9.5, 2023), (found["status"], found["value"],
                                                found["year"]))
        self.assertEqual("ILOSTAT 2023, 1 year before the survey", found["note"])
        # (C) Another published value or another year is refused.
        reply, _key = self.record(tools, published=12.0)
        self.assertIn("The lookup gives 9.5", reply["reason"])
        reply, _key = self.record(tools, year=2024)
        self.assertIn("The lookup used the year 2023", reply["reason"])
        # (C) Other filters name another lookup.
        reply, _key = self.record(tools, filters={"sex": "SEX_M",
                                                  "classif1": "AGE_YTHADULT_YGE15"})
        self.assertIn("Look up", reply["reason"])
        # (W) The same values pass.
        reply, _key = self.record(tools, published=9.5, year=2023)
        self.assertEqual("recorded", reply["status"])
        self.assertEqual(["2023, 1 year before the survey"], reply["flags"])

    def test_the_nearest_year_is_flagged_on_the_card(self):
        tools = self.tools(opener=opener_of(UNE_2023))
        self.lookup(tools, filters=UNE_FILTERS)
        self.record(tools)
        lines = screen_lines(self.card)
        self.assertEqual("source                              year published    ours"
                         "     gap", lines[0])
        self.assertEqual(f"ILOSTAT UNE_DEAP_SEX_AGE_RT_A       2023       9.5    "
                         f"{UNEMPLOYED:.1f}     {UNEMPLOYED - 9.5:.1f}", lines[1])
        # The next line holds the pairing, the filters and ours in words. It
        # folds within the card.
        self.assertTrue(lines[2].startswith("  ILOSTAT unemployment rate 15+"))
        self.assertIn("ILOSTAT unemployment rate 15+ vs ours lstatus 2 among 1, 2 "
                      "(classif1 AGE_YTHADULT_YGE15, sex SEX_T, LFS - Labour Force "
                      "Survey); ours lstatus 2 among 1, 2, aged 15+, both sexes",
                      " ".join(line.strip() for line in lines))
        self.assertTrue(all(len(line) <= bt.CARD_WIDTH for line in lines))
        self.assertIn("  flag 2023, 1 year before the survey", lines)
        self.assertEqual(bt.OURS_LINE, lines[-1])
        # A record of rows only has none of the lines of a fill.
        text = "\n".join(lines)
        self.assertNotIn("lookups are off", text)
        self.assertNotIn("no official report", text)
        # The unicode glyphs give the flag of the brief: "⚑ 2024, 1 year
        # before the survey" (here 2023).
        self.assertIn("  \u2691 2023, 1 year before the survey",
                      bt.card_lines(Glyphs(), self.card, "lstatus"))

    def test_a_value_of_the_survey_year_has_no_year_flag(self):
        opener = Opener(ilostat={UNE: [("SEX_T", "AGE_YTHADULT_YGE15", None, 2024,
                                        9.5, "LFS - Labour Force Survey")]})
        tools = self.tools(opener=opener)
        found, _key = self.lookup(tools, filters=UNE_FILTERS)
        self.assertIsNone(found["note"])
        reply, _key = self.record(tools)
        self.assertEqual([], reply["flags"])
        self.assertFalse(any("before the survey" in line or "after the survey" in line
                             for line in screen_lines(self.card)))

    def test_a_gap_of_more_than_10_points_is_flagged(self):
        for value, flagged in ((UNEMPLOYED - 10.0, False), (UNEMPLOYED - 10.1, True),
                               (UNEMPLOYED + 12.0, True)):
            with self.subTest(value=value):
                (self.card / bt.COMPARISON_FILE).unlink(missing_ok=True)
                (self.folder / benchmarks.CACHE_NAME).unlink(missing_ok=True)
                opener = Opener(wdi={"SL.UEM.TOTL.ZS": [(2024, round(value, 1))]})
                tools = self.tools(opener=opener)
                self.lookup(tools, indicator="SL.UEM.TOTL.ZS")
                reply, _key = self.record(tools, source="WDI", indicator="SL.UEM.TOTL.ZS",
                                          filters={})
                self.assertEqual("recorded", reply["status"])
                lines = screen_lines(self.card)
                self.assertEqual(flagged, any(line.startswith("flag a gap of")
                                              for line in lines), lines)

    def test_a_breakdown_needs_pick_and_among(self):
        rows = [("SEX_T", "AGE_YTHADULT_YGE25", level, 2024, value, "LFS")
                for level, value in (("EDU_ISCED11_TOTAL", 1000.0), ("EDU_ISCED11_2", 500.0),
                                     ("EDU_ISCED11_3", 300.0), ("EDU_ISCED11_6", 200.0))]
        tools = self.tools(opener=Opener(ilostat={"POP_XWAP_SEX_AGE_EDU_NB_A": rows}))
        filters = {"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE25"}
        found, _key = self.lookup(tools, indicator="POP_XWAP_SEX_AGE_EDU_NB_A",
                                  filters=filters)
        self.assertEqual(4, len(found["rows"]))
        base = {"indicator": "POP_XWAP_SEX_AGE_EDU_NB_A", "filters": filters}
        # (C) No pick, or no among for a series of counts, is refused.
        reply, _key = self.record(tools, **base)
        self.assertIn("Name the codes of the published part in pick", reply["reason"])
        reply, _key = self.record(tools, **base, pick=["EDU_ISCED11_3", "EDU_ISCED11_6"])
        self.assertIn("This series gives counts", reply["reason"])
        reply, _key = self.record(tools, **base, pick=["EDU_ISCED11_9"],
                                  among=["EDU_ISCED11_TOTAL"])
        self.assertIn("not rows of the lookup: EDU_ISCED11_9", reply["reason"])
        # (W) The share of ISCED 3 and 6 among the total: code computes it.
        reply, _key = self.record(tools, **base, pick=["EDU_ISCED11_3", "EDU_ISCED11_6"],
                                  among=["EDU_ISCED11_TOTAL"])
        self.assertEqual(("recorded", 50.0), (reply["status"], reply["row"]["published"]))
        row = bt.read_record(self.card)["rows"][-1]
        self.assertEqual(["EDU_ISCED11_3", "EDU_ISCED11_6"], row["pick"])
        # (C) Two rates do not add up.
        rates = [("SEX_T", "AGE_YTHADULT_YGE15", None, 2024, 9.5, "LFS"),
                 ("SEX_M", "AGE_YTHADULT_YGE15", None, 2024, 8.0, "LFS")]
        tools = self.tools(opener=Opener(ilostat={UNE: rates}))
        self.lookup(tools, filters={"classif1": "AGE_YTHADULT_YGE15"})
        reply, _key = self.record(tools, filters={"classif1": "AGE_YTHADULT_YGE15"},
                                  pick=["SEX_T", "SEX_M"])
        self.assertIn("Rates do not add up", reply["reason"])
        reply, _key = self.record(tools, filters={"classif1": "AGE_YTHADULT_YGE15"},
                                  pick=["SEX_T"])
        self.assertEqual(9.5, reply["row"]["published"])

    def test_a_report_row_keeps_the_quote_check(self):
        pages = {("technical-report", 4): "Chapter 3\n" + TABLE + "\nMore text."}
        tools = self.tools(report=True, pages=pages)
        base = {"source": "report", "document_id": "technical-report", "page": 4,
                "table": "Table 3.1", "age_group": "aged 15 and over",
                "published": 10.2, "indicator": None, "filters": None,
                "quote": "Unemployment rate of persons aged 15 and over: 10.2 percent"}
        base = {key: value for key, value in base.items() if value is not None}
        # (C) A quote that is not on the page, a figure that is not in the
        # quote, a short quote and another page are refused.
        for change, words in (({"quote": "Unemployment rate of all persons: 10.2 percent"},
                               "The quote is not on page 4"),
                              ({"published": 11.0}, "The figure 11 is not in the quote"),
                              ({"quote": "10.2 percent"}, "Quote at least 12 characters"),
                              ({"page": 3}, "The quote is not on page 3")):
            with self.subTest(change=change):
                reply, key = self.record(tools, **{**base, **change})
                self.assertEqual("refused", reply["status"])
                self.assertIn(words, reply["reason"])
                self.assertIsNone(key)
        self.assertIsNone(bt.read_record(self.card))
        # (W) The quote on the page: the row, with no quote in the file.
        reply, _key = self.record(tools, **base)
        self.assertEqual(("recorded", 10.2, 2024), (reply["status"],
                                                    reply["row"]["published"],
                                                    reply["row"]["year"]))
        held = (self.card / bt.COMPARISON_FILE).read_text(encoding="utf-8")
        self.assertNotIn("persons aged 15 and over: 10.2", held)
        self.assertTrue(json.loads(held)["rows"][0]["quote_checked"])
        lines = screen_lines(self.card)
        self.assertTrue(lines[1].startswith("report p.4 Table 3.1"), lines)
        # (C) With no report listed, a report row is refused.
        tools = self.tools(report=False, pages=pages)
        reply, _key = self.record(tools, **base)
        self.assertIn("no official report in Doc", reply["reason"])

    def test_rows_join_the_record_of_the_fill(self):
        fill = {"schema_version": "1.0", "variable": "lstatus", "country": "TST",
                "survey_year": 2024, "inputs_missing": [],
                "report": {"status": "none", "documents": [], "calls": 0, "figures": []},
                "lookups": {"allowed": True, "found": [], "none": [],
                            "budget_spent": False}, "shares": []}
        (self.card / bt.COMPARISON_FILE).write_text(json.dumps(fill), encoding="utf-8")
        tools = self.tools(opener=opener_of(UNE_2023))
        self.lookup(tools, filters=UNE_FILTERS)
        self.record(tools)
        self.record(tools)
        record = bt.read_record(self.card)
        # The fill part stays; the same row twice is one row.
        self.assertEqual(fill["report"], record["report"])
        self.assertEqual(1, len(record["rows"]))
        lines = screen_lines(self.card)
        self.assertIn(bt.NO_REPORT, lines)
        self.assertTrue(any(line.startswith("ILOSTAT UNE_DEAP_SEX_AGE_RT_A") for line in lines))


class TheLimitTests(CardCase):
    def test_3_lookups_and_a_search_does_not_count(self):
        opener = Opener(wdi={"SL.UEM.TOTL.ZS": [(2024, 9.0)], "SP.POP.TOTL": [(2024, 1.0)],
                             "SL.TLF.CACT.ZS": [(2024, 60.0)],
                             "SL.EMP.TOTL.SP.ZS": [(2024, 55.0)]})
        tools = self.tools(opener=opener)
        hits, key = self.call(tools, bt.SEARCH_ILOSTAT_TOOL, words="unemployment rate")
        self.assertEqual(UNE, hits["series"][0]["id"])
        self.assertIsNotNone(key)
        for number, indicator in enumerate(("SL.UEM.TOTL.ZS", "SP.POP.TOTL",
                                            "SL.TLF.CACT.ZS"), start=1):
            reply, _key = self.lookup(tools, indicator=indicator)
            self.assertEqual(("found", 3 - number), (reply["status"],
                                                     reply["lookups_left"]))
            # A search between the lookups does not count.
            self.call(tools, bt.SEARCH_WDI_TOOL, words="employment")
        # (C) The fourth lookup is refused, with no web call.
        before = len(opener.urls)
        reply, key = self.lookup(tools, indicator="SL.EMP.TOTL.SP.ZS")
        self.assertEqual("refused", reply["status"])
        self.assertIn("The 3 lookups of lstatus are used", reply["reason"])
        self.assertIsNone(key)
        self.assertEqual(before, len(opener.urls))
        # (W) A search still works after the lookups.
        hits, _key = self.call(tools, bt.SEARCH_ILOSTAT_TOOL, words="labour force")
        self.assertEqual("found", hits["status"])
        # The catalogues were downloaded once each.
        self.assertEqual(1, opener.urls.count(benchmarks.ILOSTAT_TOC_URL))

    def test_a_cached_answer_counts_as_today(self):
        opener = Opener(wdi={"SL.UEM.TOTL.ZS": [(2024, 9.0)]})
        self.lookup(self.tools(opener=opener), indicator="SL.UEM.TOTL.ZS")
        # A new session answers from the cache with no web call, and the
        # answer still counts against the 3 lookups.
        tools = self.tools(opener=no_web)
        reply, _key = self.lookup(tools, indicator="SL.UEM.TOTL.ZS")
        self.assertEqual(("found", 2), (reply["status"], reply["lookups_left"]))

    def test_a_search_with_no_catalogue_is_one_refusal(self):
        def broken(url):
            raise OSError("no route to host")
        reply, key = self.call(self.tools(opener=broken), bt.SEARCH_ILOSTAT_TOOL,
                               words="unemployment")
        self.assertEqual({"status": "refused", "reason": (
            "The ILOSTAT catalogue did not download (OSError). Continue without the "
            "search.")}, reply)
        self.assertIsNone(key)
        self.assertFalse((self.folder / benchmarks.CATALOGUE_NAME).exists())



# ---------------------------------------------------------------------------
# the [s] conversation of a GEO run (brief item 6)
# ---------------------------------------------------------------------------

# 40 invented people of the urban card: 25 urban (weight 2), 15 rural
# (weight 1). The GEO fixture holds 4 rows, so the tests give the share 40.
URBAN = [1] * 25 + [0] * 15
URBAN_WEIGHT = [2.0] * 25 + [1.0] * 15
URBAN_SHARE = round(100 * 50 / 65, 1)
URBAN_WDI = "SP.URB.TOTL.IN.ZS"
COMPARE = "Compare the urban share with WDI."
QUESTION = "Which column gives urban, and how many codes does it have?"
PAIRING = "WDI urban population share vs ours urban 1 among 0, 1"
CARD_FILES = ("proposal.json", "acceptance.json", "result.json", "checker.json")


def digests(root: Path) -> dict[str, str]:
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in CARD_FILES if (root / name).is_file()}


class TheConversationTests(unittest.TestCase):
    """The GEO run through harmonize.run with a yes to the lookups. The run's
    store and the card's result are the 40 invented people above."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        bt.clear()
        self.addCleanup(bt.clear)
        self.opener = Opener(wdi={URBAN_WDI: [(2023, 58.0)]})
        store = Store(weight=URBAN_WEIGHT)

        def bind(survey, _store):
            found = bt.context_of(survey)
            if found is not None:
                found.store = store

        for name, value in (("OPENER", self.opener), ("bind_store", bind),
                            ("card_values", lambda *_a, **_k: (lambda: list(URBAN)))):
            patch = mock.patch.object(bt, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_geo(self, turns, *messages):
        """The run: the plan and questionnaire yes, a no to the fetch, [a] on
        subnatid1, [s] on urban with the messages, an empty line, then [a]
        on urban. ``turns`` gives the calls of each
        turn. It returns the code, the lines, the replies of each turn, the
        tool names of each turn and the digests of the card files at the
        first turn."""
        script = run_tests.Script()
        built: list[list] = []
        offered: list[list[str]] = []
        replies: list[list] = []
        held: dict[str, dict] = {}
        queue = list(turns)

        def talk(opening, first):
            offered.append([tool["name"] for tool in built[-1]])
            if not held:
                attempt = self.case.current("urban")
                held["files"] = digests(attempt)
                held["attempt"] = attempt
            return queue.pop(0) if queue else []

        script.talk_with = talk
        script.talk_reply = f"WDI 2023: 58.0. Ours: {URBAN_SHARE}."

        def factory(provider, system, tools, dispatch, *, observer=None):
            runner = script.factory(provider, system, tools, dispatch, observer=observer)
            built.append(tools)
            return runner

        answers = ["yes", "yes", *(("no",) if bt.needs_fetch(self.case.survey) else ()),
                   "a", "s", *messages, "", "a"]
        ask, lines = self.case.answers(*answers)
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=factory):
            code = harmonize.run(
                self.case.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="GEO"),
                section="GEO")
        for item in script.sessions:
            if item.get("kind") == "card_conversation_task":
                replies = item["replies"]
        return code, lines, replies, offered, held

    def compare_turn(self, *, submit=False):
        calls = [(bt.LOOKUP_TOOL, {"variable": "urban", "indicator": URBAN_WDI}),
                 (bt.RECORD_TOOL, {"variable": "urban", "source": "WDI",
                                   "indicator": URBAN_WDI,
                                   "ours": {"codes": [1], "among": [0, 1]},
                                   "pairing": PAIRING})]
        if submit:
            import geo_fixtures as geo  # noqa: PLC0415
            calls.append(("submit_variable_proposal",
                          {"variable": "urban", "proposal": geo.urban_recode()}))
        return calls

    def test_every_message_gets_the_tools_and_the_question_comes_at_the_call(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_compare_gets_the_tools_and_a_plain_message_does_not. It
        # asserted that only COMPARE got the comparison tools, that COMPARE
        # got no request_change, that the "yes" answered the token question
        # before COMPARE was sent, and that the record call of QUESTION got
        # NOT_ASKED_COMPARE. (W) Both messages now get the comparison tools
        # and request_change. The token question comes at the first
        # comparison tool of each message: lookup_benchmark asks nothing,
        # record_comparison asks. The "yes" allows the record of COMPARE,
        # and (C) the "no" refuses the record of QUESTION.
        code, lines, replies, offered, _held = self.run_geo(
            [self.compare_turn(),
             [(bt.RECORD_TOOL, {"variable": "urban", "source": "WDI",
                                "indicator": URBAN_WDI,
                                "ours": {"codes": [1], "among": [0, 1]},
                                "pairing": PAIRING})]],
            COMPARE, "yes", QUESTION, "no")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-27, the card agent): the one session offers the
        # submit tool in every message, and request_change is gone. The
        # test asserted request_change and no submit tool. Owner,
        # 2026-10-26: "Yes please" (one session).
        compare, plain = offered
        for names in (compare, plain):
            for name in (bt.SEARCH_ILOSTAT_TOOL, bt.SEARCH_WDI_TOOL, bt.SHARES_TOOL,
                         bt.RECORD_TOOL, bt.LOOKUP_TOOL,
                         "submit_variable_proposal"):
                self.assertIn(name, names)
        self.assertEqual(2, text.count(stored_compare.CALL_LEAD))
        self.assertEqual(1, text.count(stored_compare.CALL_SKIPPED))
        self.assertNotIn(stored_compare.NOT_STORED, text)
        # The question comes after the message, at the call.
        self.assertLess(text.index(COMPARE), text.index(stored_compare.CALL_LEAD))
        found, recorded, refused = replies
        self.assertEqual(("found", 58.0, 2023), (found["status"], found["value"],
                                                 found["year"]))
        self.assertEqual(("recorded", URBAN_SHARE, 58.0),
                         (recorded["status"], recorded["row"]["ours"],
                          recorded["row"]["published"]))
        self.assertEqual({"status": "refused",
                          "reason": card_conversation.COMPARE_DECLINED}, refused)
        # The card shows again with the new row, its year flag and its gap.
        self.assertEqual(2, lines.count(run_tests.TITLES["urban"]))
        again = lines[max(index for index, line in enumerate(lines)
                          if line == run_tests.TITLES["urban"]):]
        block = "\n".join(again)
        self.assertIn(f"WDI SP.URB.TOTL.IN.ZS               2023      58.0    "
                      f"{URBAN_SHARE}    {URBAN_SHARE - 58.0:.1f}", block)
        self.assertIn("flag 2023, 1 year before the survey", block)
        self.assertIn(f"flag a gap of {URBAN_SHARE - 58.0:.1f} points: ours "
                      f"{URBAN_SHARE}%, WDI 58.0% (SP.URB.TOTL.IN.ZS, 2023)", block)
        self.assertIn("urban approved", text)

    def test_a_comparison_leaves_the_proposal_and_the_approval_unchanged(self):
        # CHANGED (2026-10-04, code compare): "yes" answers the token question
        # that a comparison request now gets before any request (the card
        # holds no stored series, because the run answered no to the fetch).
        # This is an input change only; no assertion changed. Owner,
        # 2026-10-04: "we need to ask that first, say, the information
        # requested ins not part of the stored series, do you want to use
        # tokens to read?".
        # CHANGED (2026-10-08, no word triggers): the "yes" now answers the
        # question at the record call. The submit call was refused with
        # COMPARE_ONLY (a word of compare); it is now refused with
        # QUESTION_ONLY, because the session is in question mode and the
        # agent did not call request_change. The proposal stays as it is.
        # CHANGED (2026-10-27, the card agent): code no longer refuses a
        # submit call in a message that compares. The prompt rule "A
        # comparison never changes the proposal" holds it, so the scripted
        # agent of a comparison sends no submit call (compare_turn with no
        # submit). The test sent one and asserted the refusal QUESTION_ONLY.
        # The checks that the proposal and the approval do not change are
        # as before. Owner, 2026-10-26: "Yes please" (one session).
        code, lines, replies, offered, held = self.run_geo(
            [self.compare_turn()], COMPARE, "yes")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertFalse(hasattr(card_conversation, "QUESTION_ONLY"))
        self.assertNotIn("Revised urban proposal received", "\n".join(lines))
        attempt = held["attempt"]
        attempts = sorted((self.case.work / "variables" / "urban" / "attempts").iterdir())
        self.assertEqual([attempt], attempts)
        self.assertEqual(attempt, self.case.current("urban"))
        self.assertEqual(held["files"], digests(attempt))
        self.assertFalse((attempt / proposal_review.RETRY_RECORD).exists())
        # The approval of [a] is the approval of the same attempt.
        self.assertTrue((attempt / proposal_review.APPROVAL_RECORD).is_file())
        self.assertEqual(1, len(bt.read_record(attempt)["rows"]))

    def test_a_message_that_names_a_source_keeps_the_submit_tool(self):
        # Owner: "it should just do what i told it to do". A change request
        # can name a source; it gets the comparison tools and the submit tool.
        # CHANGED (2026-10-04, code compare): "yes" answers the token question
        # that a message with the comparison tools now gets before any
        # request, because the comparison tools can make a look-up (the card
        # holds no stored series, because the run answered no to the fetch).
        # This is an input change only; no assertion changed. Owner,
        # 2026-10-04: "sometimes we will ask for variables outside the
        # series, we need to ask that first".
        # CHANGED (2026-10-08, no word triggers): the message opens question
        # mode now, so its way to a change is request_change; the test
        # asserted the submit tool. The "yes" is gone from the input,
        # because no question comes before the message, and the agent calls
        # no comparison tool.
        code, lines, _replies, offered, _held = self.run_geo(
            [[]], "Recode urban as WDI defines it.")
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-27, the card agent): the submit tool comes with
        # the comparison tools again. It asserted request_change. Owner,
        # 2026-10-26: "Yes please" (one session).
        self.assertIn(bt.RECORD_TOOL, offered[0])
        self.assertIn("submit_variable_proposal", offered[0])
        self.assertNotIn(stored_compare.QUESTION, "\n".join(lines))

    def test_every_message_gets_the_document_tools(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_check_the_codes_reads_nothing_and_search_does (addition B of
        # the brief). It asserted that "Check the codes of urban." offered no
        # document tool, that "Search the questionnaire for urban." did,
        # that TALK_HELP named each word of LOOKUP_WORDS and the words of
        # asks_documents and asks_lookup. Owner, 2026-10-08: "please no word
        # triggers". (W) Both messages get the document tools, and the agent
        # decides. (C) An agent that reads nothing makes no document call.
        code, lines, replies, offered, _held = self.run_geo(
            [[], []], "Check the codes of urban.", "Search the questionnaire for urban.")
        self.assertEqual(0, code, "\n".join(lines))
        for names in offered:
            self.assertIn("search_questionnaire", names)
            self.assertIn("read_questionnaire_pages", names)
        self.assertEqual([], replies)
        for name in ("LOOKUP_WORDS", "asks_documents", "asks_lookup"):
            self.assertFalse(hasattr(card_conversation, name))

    def test_a_refused_row_shows_no_card_again(self):
        # (C) A row that code refuses changes nothing, so the card shows once.
        # CHANGED (2026-10-08, no word triggers): the "yes" now answers the
        # token question at the record call, not before the message. This is
        # a change of the input order only; no assertion changed.
        # CHANGED (2026-10-04, code compare): "yes" answers the token question
        # that a comparison request now gets before any request (the card
        # holds no stored series, because the run answered no to the fetch).
        # This is an input change only; no assertion changed. Owner,
        # 2026-10-04: "we need to ask that first, say, the information
        # requested ins not part of the stored series, do you want to use
        # tokens to read?".
        code, lines, replies, _offered, _held = self.run_geo(
            [[(bt.RECORD_TOOL, {"variable": "urban", "source": "WDI",
                                "indicator": URBAN_WDI,
                                "ours": {"codes": [1], "among": [0, 1]},
                                "pairing": PAIRING})]], COMPARE, "yes")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual("refused", replies[0]["status"])
        self.assertEqual(1, lines.count(run_tests.TITLES["urban"]))

    def test_the_report_with_no_report_in_doc(self):
        # CHANGED (2026-10-08, no word triggers): the "yes" now answers the
        # token question at the record call. The test asserted that the
        # message offered no document tool and that the search got the
        # refusal NOT_ASKED. Every message offers the document tools now, so
        # the search runs; the row is still refused, because Doc lists no
        # official report.
        # CHANGED (2026-10-04, code compare): "yes" answers the token question
        # that a comparison request now gets before any request (the card
        # holds no stored series, because the run answered no to the fetch).
        # This is an input change only; no assertion changed. Owner,
        # 2026-10-04: "we need to ask that first, say, the information
        # requested ins not part of the stored series, do you want to use
        # tokens to read?".
        code, lines, replies, offered, _held = self.run_geo(
            [[(bt.RECORD_TOOL, {"variable": "urban", "source": "report",
                                "document_id": "technical-report", "page": 1,
                                "published": 60.0, "quote": "Urban share: 60.0 percent",
                                "ours": {"codes": [1]}, "pairing": PAIRING}),
              ("search_questionnaire", {"query": "urban share"})]],
            "Compare the urban share with the official report.", "yes")
        self.assertEqual(0, code, "\n".join(lines))
        # No report in Doc: the row is refused, and the search runs.
        self.assertIn(bt.RECORD_TOOL, offered[0])
        self.assertIn("search_questionnaire", offered[0])
        self.assertIn("no official report in Doc", replies[0]["reason"])
        self.assertNotEqual("refused", replies[1].get("status"), replies[1])


class TheCardValuesTests(unittest.TestCase):
    """card_values computes the card's result again, and its revision must be
    the revision of the card."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        bt.clear()
        self.addCleanup(bt.clear)

    def test_the_result_of_the_card_comes_back(self):
        code, lines = self.case.front_door(run_tests.Script(), "yes", "a", "k")
        self.assertEqual(0, code, "\n".join(lines))
        import approved_columns  # noqa: PLC0415
        import run_common  # noqa: PLC0415

        attempt = self.case.current("urban")
        payload = self.case.payload()
        bt.register(bt.RunContext(survey=self.case.survey, folder=self.case.work,
                                  country="TST", year=2024, lookups=True,
                                  store=approved_columns.ApprovedColumns()))
        values = bt.card_values(self.case.survey, payload, attempt, section="GEO",
                                column_loader=run_common._column_loader(payload))
        # (W) Urban_Rural 1, 2, 1, 1 gives urban 1, 0, 1, 1.
        self.assertEqual([1, 0, 1, 1], [int(value) for value in values()])
        # (C) A result of another revision is refused.
        result = json.loads((attempt / "result.json").read_text(encoding="utf-8"))
        result["result_revision"] = "0" * 64
        (attempt / "result.json").write_text(json.dumps(result), encoding="utf-8")
        values = bt.card_values(self.case.survey, payload, attempt, section="GEO",
                                column_loader=run_common._column_loader(payload))
        with self.assertRaises(bt.CardValuesError):
            values()


# ---------------------------------------------------------------------------
# the note of a card that keeps the note: the lstatus card (brief item 6)
# ---------------------------------------------------------------------------


class TheNoteTests(unittest.TestCase):
    """review_attempt on a GEO card that waits in review, with no
    conversation: [s] asks for a note and saves the retry.

    CHANGED (2026-10-08, no word triggers): review_attempt had a compare
    callback, and a note with a word of compare or benchmark ran the
    comparison in place of the retry. The parameter is gone, so every note
    saves the retry."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        code, lines = self.case.front_door(run_tests.Script(), "yes", "a", "k")
        self.assertEqual(0, code, "\n".join(lines))
        self.attempt = self.case.current("urban")

    def review(self, *answers):
        asked: list = []
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        decision = proposal_review.review_attempt(
            self.attempt, screen=plan_page.Screen(say=lines.append, ask=ask))
        return decision, asked, lines

    def test_review_attempt_has_no_compare_parameter(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_note_that_asks_to_compare_runs_the_comparison. It asserted
        # that "Compare the urban share with WDI." ran the compare callback,
        # saved no retry and showed the card again. (C) The parameter is
        # gone, so a call with it fails.
        import inspect  # noqa: PLC0415

        self.assertNotIn("compare", inspect.signature(
            proposal_review.review_attempt).parameters)
        self.assertFalse(hasattr(proposal_review, "_asks_compare"))
        with self.assertRaises(TypeError):
            proposal_review.review_attempt(
                self.attempt, screen=plan_page.Screen(say=lambda _line: None,
                                                      ask=lambda _prompt: None),
                compare=lambda *_args: True)

    def test_every_note_saves_the_retry(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_another_note_saves_the_retry, with the note of the run and a
        # note that names a source. (W) A note with the word compare saves
        # the retry too now.
        for note in (run_tests.NOTE, "Use the WDI definition of urban.",
                     "Compare the urban share with WDI."):
            with self.subTest(note=note):
                (self.attempt / proposal_review.RETRY_RECORD).unlink(missing_ok=True)
                decision, asked, _lines = self.review("s", note)
                self.assertEqual([], asked)
                self.assertEqual(("retry", note), (decision.decision,
                                                   decision.instructions))
                self.assertTrue((self.attempt / proposal_review.RETRY_RECORD).is_file())


class CallsRunner:
    """A runner that sends one request for each list of calls, through the
    real dispatch and observer, while the session goes on."""

    def __init__(self, dispatch, observer, calls, reply):
        self.dispatch = dispatch
        self.observer = observer
        self.calls = list(calls)
        self.reply = reply
        self.requests = 0
        self.replies: list = []
        self.opening = None
        self.should_stop = lambda: False

    def configure_limits(self, *, max_requests, should_stop):
        self.should_stop = should_stop

    def queue_documents(self, documents):
        return 0

    def run_turn(self, text, *, retry_text=None):
        self.opening = json.loads(text)
        for batch in self.calls:
            if self.should_stop():
                break
            self.requests += 1
            for name, arguments in batch:
                self.replies.append(json.loads(str(self.dispatch(name, arguments))))
            self.observer({"request_no": self.requests, "status": "completed",
                           "input_tokens": 100, "output_tokens": 20,
                           "tool_calls": [name for name, _ in batch],
                           "outcomes": ["dispatched"] * len(batch),
                           "empty_reply": False, "elapsed_seconds": 0.1})
        return self.reply

    def usage(self):
        return {"requests": self.requests}


class TheCompareSessionTests(unittest.TestCase):
    """The comparison session of the lstatus card on the lstatus fixture of
    test_section_session.py (borrowed, so its tests do not run twice)."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        bt.clear()
        self.addCleanup(bt.clear)
        self.folder = self.root / "Work" / "harmonization"
        self.card = self.folder / "variables" / "lstatus" / "attempts" / "a1"
        self.card.mkdir(parents=True)
        (self.card / "proposal.json").write_text('{"variable": "lstatus"}',
                                                 encoding="utf-8")
        bt.register(bt.RunContext(survey=self.root, folder=self.folder,
                                  country="TST", year=2024, lookups=True,
                                  opener=opener_of(UNE_2023),
                                  store=Store(weight=WEIGHT, age=AGE)))

    def session(self, calls, message="Compare the unemployment rate with ILOSTAT."):
        held = {}

        def factory(_provider, system, tools, dispatch, *, observer=None):
            held["runner"] = CallsRunner(dispatch, observer, calls, "ILOSTAT 2023: 9.5.")
            held["tools"] = tools
            held["system"] = system
            return held["runner"]

        built = benchmark_compare.CompareSession(
            card=bt.CardBinding(root=self.card, variable="lstatus",
                                values=lambda: list(LSTATUS)),
            message=message, card_facts={"variable": "lstatus"},
            shared_payload=self.shared, task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.card / "proposal.json",
            request_log_path=self.folder / "request-log" / "today.jsonl",
            attempt_id="a1-compare", runner_factory=factory,
            output_root=self.folder)
        return built, held

    def test_the_session_compares_and_never_saves_a_proposal(self):
        import geo_fixtures as geo  # noqa: PLC0415

        before = (self.card / "proposal.json").read_bytes()
        built, held = self.session([
            [(bt.SEARCH_ILOSTAT_TOOL, {"words": "unemployment rate"})],
            [(bt.LOOKUP_TOOL, {"variable": "lstatus", "indicator": UNE,
                               "filters": UNE_FILTERS})],
            [(bt.RECORD_TOOL, {"variable": "lstatus", "source": "ILOSTAT",
                               "indicator": UNE, "filters": UNE_FILTERS,
                               "ours": OURS, "pairing": "ILOSTAT 15+ vs ours"})],
            [("submit_variable_proposal", {"variable": "lstatus",
                                           "proposal": geo.urban_recode()})]])
        names = [tool["name"] for tool in held["tools"]]
        self.assertEqual([bt.LOOKUP_TOOL, bt.SEARCH_ILOSTAT_TOOL, bt.SEARCH_WDI_TOOL,
                          bt.SHARES_TOOL, bt.RECORD_TOOL], names)
        self.assertEqual("ILOSTAT 2023: 9.5.", built.ask())
        runner = held["runner"]
        self.assertEqual(benchmark_compare.COMPARE_TASK, runner.opening["message_type"])
        self.assertEqual("Compare the unemployment rate with ILOSTAT.",
                         runner.opening["person_message"])
        search, found, recorded, submit = runner.replies
        self.assertEqual(UNE, search["series"][0]["id"])
        self.assertEqual(("found", 2023), (found["status"], found["year"]))
        self.assertEqual(("recorded", UNEMPLOYED), (recorded["status"],
                                                    recorded["row"]["ours"]))
        # (C) The submit call is refused, and nothing of the card changes.
        self.assertEqual("refused", submit["status"])
        self.assertIn("This session does not offer that tool", submit["reason"])
        self.assertEqual(before, (self.card / "proposal.json").read_bytes())
        self.assertFalse((self.card / "acceptance.json").exists())
        self.assertEqual(1, len(bt.read_record(self.card)["rows"]))
        rows = [json.loads(line) for line in
                (self.folder / "request-log" / "today.jsonl").read_text().splitlines()]
        self.assertEqual(4, len(rows))
        self.assertEqual({"card-compare"}, {row["agent"] for row in rows})
        # The prompt says what the session is, and it holds no document passage.
        self.assertIn("You cannot change the proposal in this session", held["system"])

    def test_a_note_that_names_a_listed_report_offers_the_document_tools(self):
        with mock.patch.object(bt, "report_documents",
                               lambda _documents: {"labor-form": "labor.pdf"}):
            _built, held = self.session([], message="Compare with the official report.")
            self.assertIn("search_questionnaire", [tool["name"] for tool in held["tools"]])
            # (C) A note that names no report offers no document tool.
            _built, held = self.session([], message="Compare with ILOSTAT.")
            self.assertNotIn("search_questionnaire",
                             [tool["name"] for tool in held["tools"]])
        # (C) No listed report: no document tool for the report either.
        _built, held = self.session([], message="Compare with the official report.")
        self.assertNotIn("search_questionnaire", [tool["name"] for tool in held["tools"]])

    def test_the_prompt_names_only_the_tools_of_the_session(self):
        # Added (2026-10-03, compare fix): CompareSession rendered
        # card-compare.md with every tool of a variable session and then
        # kept a part of the tools, so the prompt named the document tools
        # of a note that names no report. The prompt now gets the tools that
        # the session offers, as the other prompts do.
        universe = (bt.TOOL_NAMES | set(card_conversation.DOCUMENT_TOOLS)
                    | card_conversation.CHANGE_TOOLS
                    | {"read_column_profiles", section_session.CROSSTAB_TOOL})

        def named(held):
            offered = {tool["name"] for tool in held["tools"]}
            shown = {name for name in universe
                     if re.search(rf"\b{name}\b", held["system"])}
            # (C) The prompt names no tool that the session does not offer.
            self.assertEqual(set(), shown - offered, shown)
            return shown

        # A note that names ILOSTAT: the lookup tools and the row, no
        # document tool.
        _built, held = self.session([], message="Compare with ILOSTAT.")
        shown = named(held)
        for name in (bt.SEARCH_ILOSTAT_TOOL, bt.LOOKUP_TOOL, bt.RECORD_TOOL):
            self.assertIn(name, shown)
        self.assertNotIn("read_questionnaire_pages", shown)
        with mock.patch.object(bt, "report_documents",
                               lambda _documents: {"labor-form": "labor.pdf"}):
            # (W) A note that names a listed report: the document passage.
            _built, held = self.session([], message="Compare with the official report.")
            self.assertIn("read_questionnaire_pages", named(held))
            # (C) The lookups are off: no search and no lookup in the prompt.
            bt.context(self.folder).lookups = False
            _built, held = self.session([], message="Compare with the official report.")
            shown = named(held)
            self.assertNotIn(bt.LOOKUP_TOOL, shown)
            self.assertNotIn(bt.SEARCH_ILOSTAT_TOOL, shown)
            self.assertIn(bt.RECORD_TOOL, shown)
            self.assertNotIn("\n\n\n", held["system"])

    def test_a_card_with_no_comparison_gets_one_line_and_no_request(self):
        def no_runner(*_args, **_kwargs):
            raise AssertionError("a model runner was built")

        def compare(payload=None):
            lines: list[str] = []
            changed = benchmark_compare.compare_card(
                self.root, payload, self.card, "Compare with ILOSTAT.",
                section="LS_POINTER", column_loader=None, runner_factory=no_runner,
                screen=plan_page.Screen(say=lines.append))
            self.assertFalse(changed)
            self.assertEqual(1, len(lines), lines)
            self.assertTrue(lines[0].startswith("flag "))
            return lines[0]

        # (C) No run context, no approved weight, and no lookups with no
        # report: one line each, and no runner is built.
        found = bt.context(self.folder)
        found.store = Store(age=AGE)
        self.assertTrue(compare().endswith(benchmark_compare.NO_WEIGHT))
        found.store = Store(weight=WEIGHT, age=AGE)
        found.lookups = False
        self.assertTrue(compare(Payload(self)).endswith(benchmark_compare.NO_SOURCE))
        bt.clear()
        self.assertTrue(compare().endswith(benchmark_compare.NO_TOOLS))


class Payload:
    """The payload build of the lstatus fixture, written to the card's folder."""

    def __init__(self, case):
        folder = case.folder / "payload"
        folder.mkdir(parents=True, exist_ok=True)
        for name, value in (("shared.json", case.shared), ("task.json", case.task),
                            ("categorical.json", case.categories)):
            (folder / name).write_text(json.dumps(value), encoding="utf-8")
        self.shared_path = folder / "shared.json"
        self.task_paths = {"lstatus": folder / "task.json"}
        self.categorical_profiles_path = folder / "categorical.json"


if __name__ == "__main__":
    unittest.main()
