"""Tests for the BENCHMARK block: the fetch parsers, the cache, the
band, the allow-list gate, the report extraction and the card render.

Every model answer is scripted and every web answer is a fixture with
the real response shape. The whole module runs under a refusing
socket, which proves that no test touches the network. Every number
is invented, except the fixture values copied from the real API
shapes.
"""
from __future__ import annotations

import contextlib
import copy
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
import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402
import qindex_fakes as fakes  # noqa: E402
import qindex_fixtures  # noqa: E402

NOTE_PATH = (HERE.parent.parent.parent / "Environment Prepping"
             / "harmonization_block_design.md")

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


def no_ask(prompt):
    raise AssertionError(f"the step asked without a person: {prompt!r}")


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


# The cache the attach tests run on. Every number is invented, chosen
# so that employment_rate sits within the band and the others breach.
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


MOCK_OURS = {"employment_rate": 47.1, "unemployment_rate": 13.9,
             "share_agriculture": 16.0}

# The approved GEO 2024 mock block, as the renderer draws it. The
# shape is the golden: the column order, the dash for a missing
# source, the "⚠ " prefix on a breached row, and the counts note as
# the trailing line.
GOLDEN_BLOCK = """\
  BENCHMARK  weighted, age 15+            ours    WDI   ILOSTAT   report
             -------------------------   -----   ----   -------   ------
             ⚠ employment rate            47.1   56.9         -     47.1
             ⚠ unemployment rate          13.9   11.6       7.5     13.9
             ⚠ share agriculture          16.0   34.8      32.7        -
             (ILOSTAT shares computed from published counts)"""


def mock_render() -> str:
    card = benchmarks.attach_benchmark(fx.wage_card(), mock_cache(),
                                       MOCK_OURS)
    return card_mod.render_card(card, {}, fx.WAGE_PLACE)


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
        self.assertEqual(found["url"], (
            "https://api.worldbank.org/v2/country/GEO/indicator/"
            "SL.UEM.TOTL.ZS;SL.AGR.EMPL.ZS;SL.IND.EMPL.ZS;"
            "SL.SRV.EMPL.ZS?source=2&date=2024&format=json&per_page=60"))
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
        with tempfile.TemporaryDirectory() as tmp:
            result, _ = build_cache(Path(tmp))
            path = Path(result["path"])
            saved = json.loads(path.read_text(encoding="utf-8"))
            saved["sources"]["ilostat"]["values"]["share_agriculture"] \
                = 30.0
            path.write_text(json.dumps(saved), encoding="utf-8")
            cache = benchmarks.read_cache(path)
            card = benchmarks.attach_benchmark(
                fx.wage_card(), cache, {"share_agriculture": 16.0})
            drawn = card_mod.render_card(card, {}, fx.WAGE_PLACE)
            line = next(l for l in drawn.split("\n")
                        if "share agriculture" in l)
            self.assertIn("30.0", line)
            self.assertNotIn("32.7", line)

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


# ---------------------------------------------------------------------------
# the band, the dash and the flags
# ---------------------------------------------------------------------------


def one_row_cache(wdi_value) -> dict:
    return {"band": 1.5, "sources": {
        "wdi": {"url": None,
                "values": {"SL.EMP.TOTL.SP.ZS": wdi_value}},
        "ilostat": {"urls": [], "values": {}, "notes": {}},
        "report": {"file": None, "values": {}, "receipts": {}}}}


class TestBandAndFlags(unittest.TestCase):
    def test_a_diff_just_over_the_band_flags(self):
        card = benchmarks.attach_benchmark(
            fx.age_card(), one_row_cache(48.7),
            {"employment_rate": 47.1})
        row = card["benchmark"]["rows"][0]
        self.assertTrue(row["breach"])
        self.assertEqual(card["checker"]["verdict"], "flag")
        self.assertEqual(card["checker"]["flags"], [
            {"kind": "benchmark",
             "text": "employment rate: ours 47.1 vs WDI 48.7, "
                     "band 1.5"}])

    def test_a_diff_at_or_under_the_band_does_not_flag(self):
        for wdi_value in (48.6, 48.0, 47.1):
            card = benchmarks.attach_benchmark(
                fx.age_card(), one_row_cache(wdi_value),
                {"employment_rate": 47.1})
            row = card["benchmark"]["rows"][0]
            self.assertFalse(row["breach"], f"WDI {wdi_value} flagged")
            self.assertEqual(card["checker"]["verdict"], "ok")
            self.assertEqual(card["checker"]["flags"], [])
            drawn = card_mod.render_card(card, {}, fx.AGE_PLACE)
            self.assertNotIn("⚠", drawn)
            self.assertTrue(drawn.endswith(card_mod.KEY_ROW))

    def test_a_missing_source_renders_the_dash_and_never_flags(self):
        card = benchmarks.attach_benchmark(
            fx.age_card(), one_row_cache(None),
            {"employment_rate": 47.1})
        self.assertEqual(card["checker"]["flags"], [])
        drawn = card_mod.render_card(card, {}, fx.AGE_PLACE)
        line = next(l for l in drawn.split("\n")
                    if "employment rate" in l)
        # ours, then the three holes: WDI, ILOSTAT and report all
        # missing (the row's report value is absent in this cache).
        self.assertEqual(line.split(), ["employment", "rate", "47.1",
                                        "-", "-", "-"])
        self.assertNotIn("⚠", drawn)

    def test_one_flag_per_breached_row_and_the_flag_key_row(self):
        card = benchmarks.attach_benchmark(fx.wage_card(), mock_cache(),
                                           MOCK_OURS)
        flags = card["checker"]["flags"]
        self.assertEqual([f["kind"] for f in flags], ["benchmark"] * 3)
        self.assertEqual(len(flags),
                         sum(1 for row in card["benchmark"]["rows"]
                             if row["breach"]))
        self.assertIn("share agriculture: ours 16.0 vs WDI 34.8 / "
                      "ILOSTAT 32.7, band 1.5",
                      [f["text"] for f in flags])
        drawn = card_mod.render_card(card, {}, fx.WAGE_PLACE)
        self.assertTrue(drawn.endswith(card_mod.KEY_ROW_FLAG))

    def test_attach_benchmark_is_pure(self):
        card = fx.wage_card()
        before = copy.deepcopy(card)
        benchmarks.attach_benchmark(card, mock_cache(), MOCK_OURS)
        self.assertEqual(card, before)

    def test_the_block_never_blocks_approval(self):
        """A fully breached card still renders an approve key."""
        drawn = mock_render()
        self.assertIn("[a]pprove", drawn.split("\n")[-1])


# ---------------------------------------------------------------------------
# the allow-list gate
# ---------------------------------------------------------------------------


class TestAllowListGate(unittest.TestCase):
    def test_a_string_value_and_a_foreign_label_vanish(self):
        card = benchmarks.attach_benchmark(fx.age_card(),
                                           one_row_cache(48.0),
                                           {"employment_rate": 47.1})
        block = card["benchmark"]
        block["rows"][0]["wdi"] = "DROP THIS TEXT"
        block["rows"].append({
            "id": "employment_rate", "label": "a foreign label",
            "ours": 1.0, "wdi": 1.0, "ilostat": 1.0, "report": 1.0,
            "breach": False})
        cleaned = benchmarks.clean_benchmark(block)
        self.assertIsNone(cleaned["rows"][0]["wdi"])
        self.assertEqual(len(cleaned["rows"]), 1)
        drawn = card_mod.render_card(card, {}, fx.AGE_PLACE)
        self.assertNotIn("DROP THIS TEXT", drawn)
        self.assertNotIn("a foreign label", drawn)

    def test_a_foreign_note_vanishes_from_the_screen(self):
        card = benchmarks.attach_benchmark(fx.age_card(),
                                           one_row_cache(48.0),
                                           {"employment_rate": 47.1})
        card["benchmark"]["note"] = "raw value 12345 smuggled"
        drawn = card_mod.render_card(card, {}, fx.AGE_PLACE)
        self.assertNotIn("smuggled", drawn)

    def test_a_forged_breach_mark_is_recomputed_away(self):
        card = benchmarks.attach_benchmark(fx.age_card(),
                                           one_row_cache(48.0),
                                           {"employment_rate": 47.1})
        card["benchmark"]["rows"][0]["breach"] = True
        drawn = card_mod.render_card(card, {}, fx.AGE_PLACE)
        self.assertNotIn("⚠", drawn,
                         "the mark exists only when the numbers "
                         "justify it")


# ---------------------------------------------------------------------------
# the golden block
# ---------------------------------------------------------------------------


def note_72_blocks() -> list[str]:
    """The fenced code blocks of note section 7.2."""
    text = NOTE_PATH.read_text(encoding="utf-8")
    section = text[text.index("### 7.2"): text.index("## 8.")]
    parts = section.split("```")
    return [parts[i].strip("\n") for i in range(1, len(parts), 2)]


class TestGoldenBlock(unittest.TestCase):
    def test_the_block_renders_the_approved_shape(self):
        drawn = mock_render()
        self.assertIn(GOLDEN_BLOCK, drawn)

    def test_the_block_sits_after_numbers_and_before_transform(self):
        lines = mock_render().split("\n")
        numbers = lines.index("  NUMBERS    n 84,310   missing 2,101 "
                              "(2.4%)   Stata agrees")
        bench = next(i for i, line in enumerate(lines)
                     if line.startswith("  BENCHMARK"))
        transform = next(i for i, line in enumerate(lines)
                         if line.startswith("  TRANSFORM"))
        self.assertLess(numbers, bench)
        self.assertLess(bench, transform)

    def test_the_note_holds_the_same_block(self):
        blocks = note_72_blocks()
        self.assertEqual(blocks[0], GOLDEN_BLOCK)
        drawn = mock_render()
        for line in blocks[1].split("\n"):
            self.assertIn(line, drawn.split("\n"))

    def test_a_card_without_a_benchmark_shows_no_block(self):
        drawn = card_mod.render_card(fx.wage_card(), {}, fx.WAGE_PLACE)
        self.assertNotIn("BENCHMARK", drawn)

    def test_a_breached_row_prints_yellow_on_a_terminal(self):
        line = ("             ⚠ share agriculture          16.0   34.8"
                "      32.7        -")

        class _Terminal(io.StringIO):
            def isatty(self):
                return True

        import os  # noqa: PLC0415

        held = os.environ.pop("GLD_PLAIN", None)
        try:
            colored = card_mod.colorize(line, _Terminal())
        finally:
            if held is not None:
                os.environ["GLD_PLAIN"] = held
        self.assertEqual(colored,
                         card_mod._ANSI_YELLOW + line
                         + card_mod._ANSI_RESET)


# ---------------------------------------------------------------------------
# the ours column
# ---------------------------------------------------------------------------


class TestOursNumbers(unittest.TestCase):
    def frame(self):
        import numpy as np  # noqa: PLC0415
        import pandas as pd  # noqa: PLC0415

        nan = np.nan
        return pd.DataFrame({
            "weight": [2.0, 1.0, 1.0, 2.0, 1.0, 1.0, nan],
            "age": [30, 40, 25, 50, 10, 70, 33],
            "male": [1, 0, 1, 0, 1, 0, 1],
            "lstatus": [1, 1, 2, 3, nan, 3, 1],
            "empstat": [1, 4, nan, nan, nan, nan, 1],
            "ocusec": [1, 2, nan, nan, nan, nan, 1],
            "industrycat10": [1, 3, nan, nan, nan, nan, 1],
        })

    def test_every_measure_by_hand(self):
        found = benchmarks.ours_numbers(
            self.frame(), "weight", list(benchmarks.ROW_DEFINITIONS))
        self.assertEqual(found["employment_rate"], 42.9)
        self.assertEqual(found["employment_rate_male"], 66.7)
        self.assertEqual(found["employment_rate_female"], 25.0)
        self.assertEqual(found["unemployment_rate"], 25.0)
        self.assertEqual(found["unemployment_rate_male"], 33.3)
        self.assertEqual(found["unemployment_rate_female"], 0.0)
        self.assertEqual(found["share_agriculture"], 66.7)
        self.assertEqual(found["share_industry"], 33.3)
        self.assertEqual(found["share_services"], 0.0)
        self.assertEqual(found["share_paid_employee"], 66.7)
        self.assertEqual(found["share_self_employed"], 33.3)
        self.assertEqual(found["share_employer"], 0.0)
        self.assertEqual(found["share_non_paid"], 0.0)
        self.assertEqual(found["share_public_sector"], 66.7)

    def test_a_missing_column_is_an_honest_hole(self):
        frame = self.frame().drop(columns=["ocusec", "industrycat10"])
        found = benchmarks.ours_numbers(
            frame, "weight",
            ["share_public_sector", "share_agriculture",
             "employment_rate"])
        self.assertIsNone(found["share_public_sector"])
        self.assertIsNone(found["share_agriculture"])
        self.assertEqual(found["employment_rate"], 42.9)

    def test_industrycat4_wins_over_industrycat10(self):
        frame = self.frame()
        frame["industrycat4"] = frame["industrycat10"].replace(3, 2)
        frame.loc[1, "industrycat4"] = 3.0
        found = benchmarks.ours_numbers(frame, "weight",
                                        ["share_services"])
        self.assertEqual(found["share_services"], 33.3)


# ---------------------------------------------------------------------------
# the schema pages
# ---------------------------------------------------------------------------

SCHEMA_LAB = (HERE.parent.parent.parent / "Environment Prepping"
              / "GLD Schema" / "LAB")


class TestPageRows(unittest.TestCase):
    def test_the_five_pages_declare_their_rows(self):
        self.assertEqual(
            benchmarks.page_rows(SCHEMA_LAB / "VAR-lstatus.md"),
            ["employment_rate", "employment_rate_male",
             "employment_rate_female", "unemployment_rate",
             "unemployment_rate_male", "unemployment_rate_female"])
        self.assertEqual(
            benchmarks.page_rows(SCHEMA_LAB / "VAR-empstat.md"),
            ["share_paid_employee", "share_employer",
             "share_self_employed", "share_non_paid"])
        self.assertEqual(
            benchmarks.page_rows(SCHEMA_LAB / "VAR-ocusec.md"),
            ["share_public_sector"])
        for name in ("VAR-industrycat10.md", "VAR-industrycat4.md"):
            self.assertEqual(
                benchmarks.page_rows(SCHEMA_LAB / name),
                ["share_agriculture", "share_industry",
                 "share_services"])

    def test_a_page_without_the_key_declares_no_block(self):
        self.assertEqual(
            benchmarks.page_rows(SCHEMA_LAB / "VAR-whours.md"), [])

    def test_a_foreign_id_in_a_declaration_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "VAR-x.md"
            page.write_text("---\nbenchmarks:\n  - employment_rate\n"
                            "  - made_up_row\n---\n", encoding="utf-8")
            self.assertEqual(benchmarks.page_rows(page),
                             ["employment_rate"])


# ---------------------------------------------------------------------------
# the report extraction
# ---------------------------------------------------------------------------


REPORT_ANSWER = {"values": {
    "employment_rate": {"value": 47.1, "page": 2,
                        "quote": "the employment rate was 47.1",
                        "sure": True},
    "unemployment_rate": {"value": None}}}

REPORT_KEYS = ["employment_rate", "unemployment_rate"]


class TestReportExtraction(unittest.TestCase):
    def run_extract(self, answers, adapter=None, cache_path=None,
                    pdf=None):
        adapter = adapter if adapter is not None else fakes.FakeAdapter(
            [fakes.FakeResult(copy.deepcopy(REPORT_ANSWER))])
        with tempfile.TemporaryDirectory() as tmp:
            if pdf is None:
                pdf = qindex_fixtures.build_blank_pdf(
                    Path(tmp) / "report.pdf", 2)
            with contextlib.redirect_stdout(io.StringIO()):
                result = benchmarks.extract_report(
                    pdf, REPORT_KEYS, adapter,
                    consent=scripted_ask(answers),
                    cache_path=cache_path)
        return result, adapter

    def test_a_typed_yes_stores_the_value_with_its_receipt(self):
        result, adapter = self.run_extract(["yes"])
        self.assertEqual(result["status"], "extracted")
        self.assertEqual(adapter.calls, 1)
        packet = adapter.packets[0]
        self.assertEqual(packet["payload_kind"], "pages")
        self.assertEqual(len(packet["pages"]), 2)
        self.assertEqual(packet["requested_keys"], REPORT_KEYS)
        report = result["report"]
        self.assertEqual(report["file"], "report.pdf")
        self.assertEqual(report["values"]["employment_rate"], 47.1)
        self.assertIsNone(report["values"]["unemployment_rate"])
        self.assertEqual(report["receipts"]["employment_rate"], {
            "page": 2, "quote": "the employment rate was 47.1",
            "sure": True})
        self.assertNotIn("unemployment_rate", report["receipts"],
                         "a null value carries no receipt")

    def test_a_declined_consent_calls_and_writes_nothing(self):
        adapter = fakes.FakeAdapter([])
        with tempfile.TemporaryDirectory() as tmp:
            pdf = qindex_fixtures.build_blank_pdf(
                Path(tmp) / "report.pdf", 2)
            cache_file = Path(tmp) / "benchmarks.json"
            cache_file.write_text(json.dumps(mock_cache()),
                                  encoding="utf-8")
            before = cache_file.read_text(encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                result = benchmarks.extract_report(
                    pdf, REPORT_KEYS, adapter,
                    consent=scripted_ask(["no"]),
                    cache_path=cache_file)
            self.assertEqual(result["status"], "declined")
            self.assertEqual(adapter.calls, 0)
            self.assertEqual(cache_file.read_text(encoding="utf-8"),
                             before)

    def test_the_consent_names_the_file_and_the_page_images(self):
        result, _ = self.run_extract(["no"], adapter=fakes.FakeAdapter([]))
        text = " ".join(result["consent"])
        # CHANGED (2026-09-25): the report step uses the yellow box of
        # the mock (section 18), whose title says "billable step"; the
        # lines themselves no longer carry the word BILLABLE.
        self.assertEqual(result["status"], "declined")
        self.assertIn("It makes 1 model call.", text)
        self.assertIn("report.pdf", text)
        self.assertIn("page image", text)
        self.assertIn("employment_rate", text)

    def test_the_stored_values_land_in_the_cache(self):
        adapter = fakes.FakeAdapter(
            [fakes.FakeResult(copy.deepcopy(REPORT_ANSWER))])
        with tempfile.TemporaryDirectory() as tmp:
            pdf = qindex_fixtures.build_blank_pdf(
                Path(tmp) / "report.pdf", 2)
            cache_file = Path(tmp) / "benchmarks.json"
            cache_file.write_text(json.dumps(mock_cache()),
                                  encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                result = benchmarks.extract_report(
                    pdf, REPORT_KEYS, adapter,
                    consent=scripted_ask(["yes"]),
                    cache_path=cache_file)
            self.assertEqual(result["status"], "extracted")
            saved = json.loads(cache_file.read_text(encoding="utf-8"))
            report = saved["sources"]["report"]
            self.assertEqual(report["values"]["employment_rate"], 47.1)
            self.assertEqual(report["receipts"]["employment_rate"]
                             ["page"], 2)

    def test_an_answer_off_the_schema_writes_nothing(self):
        adapter = fakes.FakeAdapter([fakes.FakeResult(
            {"values": {"employment_rate": {
                "value": "not a number", "page": 1, "quote": "q",
                "sure": True}}})])
        result, _ = self.run_extract(["yes"], adapter=adapter)
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("report", result)

    def test_an_unknown_key_refuses_before_any_consent(self):
        with self.assertRaises(ValueError) as caught:
            benchmarks.extract_report("report.pdf", ["made_up"],
                                      fakes.FakeAdapter([]),
                                      consent=no_ask)
        self.assertIn("made_up", str(caught.exception))


if __name__ == "__main__":
    unittest.main()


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
    """The fetch CLI reads the survey context and honors the consent."""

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

    def test_a_missing_context_refuses_politely(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = self._survey(tmp, with_context=False)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = benchmarks.main([str(survey), "--yes"])
            self.assertEqual(code, 1)
            self.assertIn("Run survey_context.py first", out.getvalue())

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
            self.assertIn("Fetch the benchmark rates for GEO 2024?",
                          out.getvalue())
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
