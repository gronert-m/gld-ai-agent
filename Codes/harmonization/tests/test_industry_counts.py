"""The count table of the industrycat10 card against ILOSTAT
(shortlist.COUNT_TABLES["industrycat10"], shortlist.count_table with an ISIC
version, stored_compare.compute and count_lines).

Added (2026-11-14, industry counts). The owner approved the mockup
gld-designs/release-25/item9-MOCKUP.md. The ILOSTAT side is the real public
answer of GHA 2025 (Codes/benchmarks/tests/fixtures/ilostat_gha_2025). Every
survey row, weight, age, lstatus and WDI value here is INVENTED. The module
refuses a network socket, and no model runner is built.
"""
from __future__ import annotations

import contextlib
import csv
import io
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
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import constructions  # noqa: E402
import ilostat_fixtures as ilo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import section_session  # noqa: E402
import shortlist  # noqa: E402
import stored_compare as sc  # noqa: E402
import theme  # noqa: E402
from test_benchmark_counts import Screen, Store, drawn, ilostat_part, no_runner  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;]*m")
GHA = HERE.parents[1] / "benchmarks" / "tests" / "fixtures" / "ilostat_gha_2025" / "ilo_eco.csv"
_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("an industry count test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def opener(url: str) -> str:
    """ILOSTAT answers the industry series from the GHA 2025 fixture and
    every other series with no row. WDI answers an INVENTED population."""
    if "api.worldbank.org" in url:
        asked = url.split("/indicator/", 1)[1].split("?", 1)[0].split(";")
        wdi = {"SP.POP.TOTL": 34_000_000.0, "SP.POP.1564.TO": 20_000_000.0,
               "SP.POP.65UP.TO": 1_200_000.0}
        return json.dumps([{"page": 1}, [{"indicator": {"id": name}, "date": "2025",
                                          "value": wdi.get(name)} for name in asked]])
    query = {name: value[0] for name, value in parse_qs(urlsplit(url).query).items()}
    if query["id"] != "EMP_TEMP_SEX_ECO_NB_A":
        return ilo.EMPTY
    rows = list(csv.DictReader(io.StringIO(GHA.read_text(encoding="utf-8-sig"))))
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), quoting=csv.QUOTE_ALL)
    writer.writeheader()
    for row in rows:
        if all(query.get(name) in (None, row.get(name)) for name in ilo.FILTERS):
            writer.writerow(row)
    return out.getvalue()


_CACHE: dict = {}


def gha_cache() -> dict:
    """benchmarks.json of a fetch from the GHA 2025 fixture (built once)."""
    if not _CACHE:
        with tempfile.TemporaryDirectory() as folder, \
                contextlib.redirect_stdout(io.StringIO()):
            _CACHE.update(benchmarks.build_cache(Path(folder), country="GHA", year=2025,
                                                 opener=opener, consented=True)["cache"])
    return json.loads(json.dumps(_CACHE))


# INVENTED ours: 40 employed people aged 30 for each code, with the weight
# that gives the count; 35 employed people with a blank industrycat10 (weight
# 360); 40 unemployed people with a blank industrycat10 (weight 1,000), who
# must not make the blank row; and 5 people aged 12 with code 1.
OURS = {1: 5_301_200, 2: 219_600, 3: 1_702_400, 4: 48_000, 5: 598_800,
        6: 3_566_000, 7: 507_600, 8: 290_400, 9: 158_000, 10: 1_546_000}
VALUES: list = []
WEIGHTS: list = []
AGES: list = []
LSTATUS: list = []
for _code, _people in OURS.items():
    VALUES += [_code] * 40
    WEIGHTS += [_people / 40] * 40
    AGES += [30] * 40
    LSTATUS += [1] * 40
VALUES += [None] * 35 + [None] * 40 + [1] * 5
WEIGHTS += [360.0] * 35 + [1_000.0] * 40 + [9.0] * 5
AGES += [30] * 35 + [30] * 40 + [12] * 5
LSTATUS += [1] * 35 + [2] * 40 + [1] * 5

# Case 1 of the mockup, line by line.
CASE_1 = """\
COMPARE    stored series, computed by code (no tokens)
           employed aged 15+                  ISIC     GLD       ours ILOSTAT 2025     gap  gap %
           total employed aged 15+                         13,938,000   13,939,132  -1,132   0.0%
             agriculture, hunting, fishing       A       1  5,301,200    5,257,265 +43,935  +0.8%
             mining                              B       2    219,600      227,203  -7,603  -3.3%
             manufacturing                       C       3  1,702,400    1,655,485 +46,915  +2.8%
             public utility services          D, E       4     48,000       48,767    -767  -1.6%
             construction                        F       5    598,800      611,804 -13,004  -2.1%
             commerce                         G, I       6  3,566,000    3,603,649 -37,649  -1.0%
             transport and communications     H, J       7    507,600      502,836  +4,764  +0.9%
             financial and business services   K-N       8    290,400      295,163  -4,763  -1.6%
             public administration               O       9    158,000      155,442  +2,558  +1.6%
             other services, unspecified       P-U      10  1,546,000    1,581,287 -35,287  -2.2%
             no industrycat10                                  12,600            -       -      -

           share of the employed                                 ours ILOSTAT 2025     gap  limit
           agriculture (1)                                       38.0         37.7    +0.3    0.3
           industry (2 to 5)                                     18.4         18.2    +0.2    0.3
           services (6 to 10)                                    43.5         44.0    -0.5    0.3

           source  ILOSTAT EMP_TEMP_SEX_ECO_NB_A, ISIC Rev. 4 sections (labour force survey,
             published in thousands)
           same total: ours is within 0.1% of the ILO total, so the survey and the weights are
             the same. A gap in the table is a definition or coding difference.
           ! mining differs by 3.3%, manufacturing by 2.8%, public utility services by 1.6%,
             construction by 2.1%, commerce by 1.04%, financial and business services by
             1.6%, public administration by 1.6% and other services, unspecified by 2.2%
             (limit 1%), agriculture by 0.32 points and services by 0.5 points (limit 0.3).
           no industrycat10: the employed people aged 15+ (lstatus 1) with a blank
             industrycat10. This row is not in the total of ours.
           ours: the result of this card with the approved weight, the employed aged 15+"""


class IndustryCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        bt.clear()
        self.addCleanup(bt.clear)

    def store(self, version):
        columns = {"weight": WEIGHTS, "age": AGES, "lstatus": LSTATUS}
        if version is not None:
            columns["isic_version"] = [version] * len(VALUES)
        return Store(**columns)

    def compute(self, version="isic_4", cache=None):
        found = bt.register(bt.RunContext(
            survey=Path(self._tmp.name), folder=Path(self._tmp.name), country="GHA",
            year=2025, lookups=True, opener=None, store=self.store(version)))
        return sc.compute(found, cache if cache is not None else gha_cache(),
                          "industrycat10", lambda: list(VALUES))

    def styled_card(self):
        folder = Path(self._tmp.name) / "Work" / "harmonization"
        root = folder / "variables" / "industrycat10" / "attempts" / "a1"
        root.mkdir(parents=True)
        (root / "result.json").write_text(json.dumps({"result_revision": "r1"}),
                                          encoding="utf-8")
        (folder / benchmarks.CACHE_NAME).write_text(json.dumps(gha_cache()),
                                                    encoding="utf-8")
        bt.register(bt.RunContext(survey=folder, folder=folder, country="GHA", year=2025,
                                  lookups=True, opener=None, store=self.store("isic_4")))
        with mock.patch.object(bt, "card_values",
                               lambda *_a, **_k: (lambda: list(VALUES))), \
                mock.patch.object(section_session.readiness_chat, "build_runner",
                                  side_effect=no_runner):
            self.assertTrue(sc.refresh(Path(self._tmp.name), None, root, section="IND",
                                       column_loader=None))
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        screen.styled = True
        screen.glyph_set = "unicode"
        screen.marks = theme.GLYPH_SETS["unicode"]
        proposal_review._compare_block(screen, root, "industrycat10")
        return [ANSI.sub("", line) for line in lines]


class TheGroupingTests(unittest.TestCase):
    def test_the_sections_of_each_code_equal_the_crosswalk(self):
        # (C) Each ILOSTAT section of each row maps to the GLD code of the row
        # in constructions.INDUSTRYCAT10, and each section of the crosswalk
        # is in one row.
        table = shortlist.COUNT_TABLES["industrycat10"]
        for version, prefix in (("isic_4", "ECO_ISIC4_"), ("isic_3.1", "ECO_ISIC3_")):
            with self.subTest(version=version):
                chosen = table["versions"][version]
                grouped = {code[len(prefix):]: row["codes"][0] for row in table["rows"]
                           for code in chosen["ilo"][row["key"]]}
                self.assertEqual(constructions.INDUSTRYCAT10[version], grouped)
        self.assertIs(table["versions"]["isic_3"], table["versions"]["isic_3.1"])


class TheCountTableTests(IndustryCase):
    def test_the_gha_2025_block_is_case_1_of_the_mockup(self):
        record = self.compute("isic_4")
        # (W) The block of case 1, line by line. The 40 unemployed people
        # with a blank industrycat10 are not in the blank row (12,600 is 35
        # employed people of weight 360).
        text = drawn(sc.lines(Screen(), ilostat_part(record)))
        self.assertEqual(CASE_1.splitlines(), text.splitlines())
        self.assertEqual("ISIC Rev. 4 sections", record["counts"]["words"])
        # (C) No line of the styled card passes LINE_LIMIT or cuts its text.
        lines = self.styled_card()
        self.assertTrue(any("ILOSTAT 2025" in line for line in lines))
        for line in lines:
            self.assertLessEqual(len(line), proposal_review.LINE_LIMIT, line)
            self.assertNotIn("...", line)


class TheFallbackTests(IndustryCase):
    def assert_broad_shares(self, record):
        self.assertNotIn("counts", record)
        ilostat = next(item for item in record["groups"] if item["source"] == "ILOSTAT")
        self.assertEqual(["EMP_TEMP_SEX_ECO_NB_A"], ilostat["ids"])
        self.assertEqual([37.7, 18.2, 44.0], [row["published"] for row in ilostat["rows"]])
        text = " ".join(" ".join(sc.lines(Screen(), record)).split())
        self.assertIn("ILOSTAT EMP_TEMP_SEX_ECO_NB_A, broad sectors", text)

    def test_no_sections_of_the_version_give_the_broad_shares(self):
        # (W) ISIC Rev. 3.1 against ISIC Rev. 4 sections only, a run with no
        # isic_version, and a country with broad sectors only each give the
        # broad shares, as in case 3 of the mockup.
        for version in ("isic_3.1", None):
            with self.subTest(version=version):
                self.assert_broad_shares(self.compute(version))
        cache = gha_cache()
        entry = cache[shortlist.BLOCK]["series"]["ILOSTAT EMP_TEMP_SEX_ECO_NB_A"]
        entry["counts"] = {code: value for code, value in entry["counts"].items()
                           if code.startswith("ECO_SECTOR_")}
        self.assert_broad_shares(self.compute("isic_4", cache=cache))

    def test_a_cache_from_before_asks_the_fetch_again(self):
        survey = Path(self._tmp.name)
        path = benchmarks.cache_path(survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        cache = gha_cache()
        path.write_text(json.dumps(cache), encoding="utf-8")
        # (W) The cache of today asks nothing.
        self.assertFalse(bt.needs_fetch(survey))
        # (C) An industry entry with no counts is from before: the card says
        # that the next run asks again, and the next run asks.
        del cache[shortlist.BLOCK]["series"]["ILOSTAT EMP_TEMP_SEX_ECO_NB_A"]["counts"]
        path.write_text(json.dumps(cache), encoding="utf-8")
        self.assertTrue(bt.needs_fetch(survey))
        record = self.compute("isic_4", cache=cache)
        self.assertTrue(record["counts_due"])
        text = " ".join(" ".join(sc.lines(Screen(), record)).split())
        self.assertIn(" ".join(sc.COUNTS_DUE.split()), text)


if __name__ == "__main__":
    unittest.main()
