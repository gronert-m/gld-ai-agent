"""The screens of the benchmark fetch (the mock, version 3).

In the quiet form (GLD_PILOT=1) the fetch prints one result line. By
hand it shows the question and its facts. No test makes a network
call: every opener is a fake.

CHANGED (2026-09-25, harmonization-2): these tests moved here from
Codes/harmonization/tests/test_child_screens.py with the benchmark
fetch. The last line of a fetch whose web requests all failed no
longer names the variable cards, because the cards were removed.

Every survey, rate and number in these tests is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmarks  # noqa: E402

# The environment of a child that a person runs by hand, and of one
# that the pilot starts. GLD_PLAIN and GLD_THEME are cleared, so a fake
# terminal gets the styled form.
HAND = {"GLD_PILOT": "", "GLD_PLAIN": "", "GLD_THEME": "", "GLD_TRY": "",
        "GLD_GLYPHS": ""}
PILOT = {**HAND, "GLD_PILOT": "1"}


class Tty(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


def env(values: dict[str, str]):
    return mock.patch.dict(os.environ, values)


def captured(fn, *args, stream=None, **kwargs):
    """Run ``fn`` with stdout captured. Returns (result, text)."""
    out = stream if stream is not None else io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args, **kwargs)
    return result, out.getvalue()


def lines_of(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.strip()]



def _opener(url: str) -> str:
    if "worldbank" in url:
        return json.dumps([{"page": 1}, [
            {"indicator": {"id": "SL.UEM.TOTL.ZS"}, "date": "2024",
             "value": 11.5}]])
    return ('"ref_area.label","sex.label","classif1.label","time",'
            '"obs_value"\n')


def _failing_opener(url: str) -> str:
    raise OSError("the network is off")


class TestTheBenchmarkScreens(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "TST_2026_LFS"
        harm = (self.survey / "TST_2026_LFS_V01_M_V01_A_GLD" / "Work"
                / "harmonization")
        harm.mkdir(parents=True)
        (self.survey / "TST_2026_LFS_V01_M" / "Data").mkdir(parents=True)
        (harm / "survey_context.json").write_text(json.dumps(
            {"survey": "TST_2026_LFS", "country": "GEO", "year": "2024"}),
            encoding="utf-8")

    def test_the_yes_of_the_flag_asks_nothing_and_hears_each_request(self):
        heard: list[tuple] = []
        result, text = captured(
            benchmarks.build_cache, self.survey, country="GEO", year=2024,
            opener=_opener, consented=True,
            ask=lambda _p: self.fail("the step asked a question"),
            on_request=lambda *args: heard.append(args))
        self.assertEqual("", text)
        self.assertEqual("written", result["status"])
        # CHANGED (2026-10-03, ilopop): the fake WDI answer holds no
        # population, so the fetch asks ILOSTAT for the population aged 15+
        # and the children aged 0 to 14 after the WDI answer. The count of
        # requests was 7; it is 9, and the total of the live line grows from 7
        # to 9 at the second request. Owner, 2026-10-03, on the offer "When the
        # WDI data service fails, as it did today, the run would take the
        # population from ILOSTAT instead": "Yes. take it from ILOSTAT".
        # CHANGED (2026-10-04, code compare): the full fetch also sends the 4
        # ILOSTAT requests of the stored series (shortlist.own_requests) after
        # the other requests, so each total grows by 4: 9 is 13 and 7 is 11.
        # The words of each request do not change. Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        # CHANGED (2026-10-08, empstat benchmark): the empstat series of
        # ILOSTAT gets a request of its own, so each total grows by 1: 13 is
        # 14 and 11 is 12. The words do not change. Owner, 2026-10-08: "why
        # ILOStat estimates only showing paid employee, how about
        # self-employed, etc???".
        # CHANGED (2026-10-25, benchmark counts): each total grows by 2: 14 is 16. The words do not change. The lstatus series of
        # ILOSTAT are four count series with a request each, in place of two
        # rate series with a request each, so the stored series send 7
        # requests, not 5. Owner, 2026-10-25: "So can we pull the counts
        # instead of the percent".
        # CHANGED (2026-11-14, industry counts): each total grows by 1,
        # the industry series of ILOSTAT in code form: 16 is 17 and 14 is 15.
        # The words do not change.
        self.assertEqual(17, len(heard))
        self.assertEqual((2, 17, "ILOSTAT population aged 15+ (UN estimates)"),
                         heard[1])
        self.assertEqual((3, 17, "ILOSTAT population aged 0 to 14 (UN estimates)"),
                         heard[2])
        # CHANGED (2026-10-01, B2 new constructions): the one WDI request also
        # fetches the total population (spec S5: "The benchmark step also
        # fetches the WDI total population (SP.POP.TOTL)"). The words were
        # "WDI, 9 rates". The request count stays 7, and the rate counts stay
        # over the 9 rates.
        # CHANGED (2026-10-25, benchmark counts): the total is 14, not 12: the
        # stored series send 2 more requests (the lstatus counts).
        self.assertEqual((1, 15, "WDI, 9 rates and the population"), heard[0])
        self.assertIn("ILOSTAT unemployment rate", [row[2] for row in heard])
        self.assertEqual({"wdi": (1, 9), "ilostat": (0, 11)},
                         result["counts"])

    def test_inside_the_pilot_the_fetch_prints_one_result_line(self):
        with env(PILOT):
            code, text = captured(benchmarks.main,
                                  [str(self.survey), "--yes"],
                                  opener=_opener)
        self.assertEqual(0, code)
        shown = lines_of(text)
        self.assertEqual(1, len(shown), text)
        self.assertRegex(shown[0], r"ok    benchmark rates: WDI 1 of 9, "
                                   r"ILOSTAT 0 of 11 \(\d:\d\d\)$")

    def test_by_hand_the_flag_shows_the_question_facts(self):
        with env(HAND):
            _, text = captured(benchmarks.main, [str(self.survey), "--yes"],
                               opener=_opener)
        # CHANGED (2026-10-01, B2 new constructions): the question names the
        # population (spec S5). It was "Fetch the benchmark rates for GEO
        # 2024?". What leaves the machine does not change.
        self.assertIn("Fetch the benchmark rates and the population for GEO 2024?",
                      text)
        self.assertIn("You gave --yes", text)
        self.assertIn("Now running the benchmark fetch from WDI and ILOSTAT "
                      "(free)...", text)

    def test_failed_requests_warn_and_the_run_goes_on(self):
        with env(PILOT):
            code, text = captured(benchmarks.main,
                                  [str(self.survey), "--yes"],
                                  opener=_failing_opener)
        self.assertEqual(0, code, "the run goes on")
        self.assertIn("flag  benchmark rates: WDI 0 of 9, ILOSTAT 0 of 11. "
                      "The web requests failed.", text)
        self.assertIn("The WDI fetch failed: the network is off", text)
        # CHANGED (2026-09-25, harmonization-2): the last line named the
        # variable cards, which the branch removed.
        self.assertIn("The cache keeps no value for a failed request. The "
                      "next fetch tries again.", text)


if __name__ == "__main__":
    unittest.main()
