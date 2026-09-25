"""Tests for the benchmark attach in the pipeline: the save hook in
the variable session, the code sweep at section opening, the review
loop wiring, and the D6 status line.

No test makes a model call or a network call. The cache is a written
fixture file, never a fetch. The whole module runs under a refusing
socket, which proves that no test touches the network. Every number
is invented.
"""
from __future__ import annotations

import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
CODES = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(CODES / "assembly"))
sys.path.insert(0, str(CODES / "readiness"))

import benchmarks  # noqa: E402
import brief as brief_mod  # noqa: E402
import card as card_mod  # noqa: E402
import card_fixtures as cardfx  # noqa: E402
import harmonize  # noqa: E402
import key_tools  # noqa: E402
import revisions  # noqa: E402
import simulate  # noqa: E402
import varagent_fakes as fakes  # noqa: E402
import varagent_fixtures as fx  # noqa: E402
import variable_agent as va  # noqa: E402

review = simulate._import_by_path("harmonization_review",
                                  HERE.parent / "review.py")

_HELD_SOCKET = None


class _NoNetwork:
    """A socket constructor that refuses every call."""

    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError(
            "a benchmark pipeline test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def write_cache(survey: Path, *, employment_rate_wdi=60.0,
                paid_wdi=None) -> Path:
    """A valid cache fixture file at the survey's cache path."""
    path = benchmarks.cache_path(survey)
    path.parent.mkdir(parents=True, exist_ok=True)
    values = {"SL.EMP.TOTL.SP.ZS": employment_rate_wdi}
    ilostat_values = {}
    if paid_wdi is not None:
        ilostat_values["share_paid_employee"] = paid_wdi
    cache = {"survey": survey.name, "country": "QRV", "year": 2021,
             "fetched_utc": "2026-09-24T00:00:00Z",
             "band": 1.5, "band_note": benchmarks.BAND_NOTE,
             "sources": {
                 "wdi": {"url": "recorded", "values": values},
                 "ilostat": {"urls": [], "values": ilostat_values,
                             "notes": {}},
                 "report": {"file": None, "values": {},
                            "receipts": {}}}}
    path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    return path


def labor_frame() -> pd.DataFrame:
    """A frame with the harmonized columns the measures need. The
    weighted employment rate is 50.0 exactly."""
    rows = []
    for number in range(60):
        rows.append({"weight": 1.0, "age": 30.0,
                     "male": float(number % 2),
                     "lstatus": 1.0 if number < 30 else 3.0,
                     "empstat": 1.0 if number < 30 else float("nan")})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# the save hook
# ---------------------------------------------------------------------------


DECLARED_WAGE_PAGE = fx.GLD_PAGES["wage"].replace(
    "variable_name: wage\n",
    "variable_name: wage\nbenchmarks:\n  - employment_rate\n")


class HookCase(unittest.TestCase):
    """The wage session with a declared page and sibling columns."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.paths = fx.write_survey(self.root)
        self.survey = self.root / fx.SURVEY
        page = self.root / "gld_schema" / "LAB" / "VAR-wage.md"
        page.write_text(DECLARED_WAGE_PAGE, encoding="utf-8")

    def add_labor_columns(self, *, drop=()):
        frame = fx.persons_frame()
        extra = labor_frame()
        for name in extra.columns:
            if name not in drop:
                frame[name] = extra[name]
        pyreadstat.write_dta(
            frame, str(self.paths["data_dir"] / "persons.dta"),
            column_labels=fx.COLUMN_LABELS,
            variable_value_labels=fx.VALUE_LABELS)

    def run_wage(self):
        reader = key_tools.DatasetReader(self.paths["data_dir"])
        brief = brief_mod.build_brief("wage", self.paths)
        session = va.VariableSession(
            brief, reader, question_index=fx.QUESTION_INDEX,
            survey_dir=self.survey,
            benchmark_cards_dir=self.paths["cards_dir"])
        fake = fakes.HappyA(session)
        result = va.run_variable_agent(brief, reader, fake,
                                       session=session,
                                       cards_dir=self.paths["cards_dir"])
        return result, fake, session

    def test_the_block_lands_on_the_returned_and_saved_card(self):
        self.add_labor_columns()
        cache_file = write_cache(self.survey, employment_rate_wdi=60.0)
        result, fake, session = self.run_wage()
        self.assertEqual(result["status"], "pending_review")
        card = result["card"]
        block = card["benchmark"]
        self.assertEqual([row["id"] for row in block["rows"]],
                         ["employment_rate"])
        row = block["rows"][0]
        self.assertEqual(row["ours"], 50.0)
        self.assertEqual(row["wdi"], 60.0)
        self.assertTrue(row["breach"])
        self.assertEqual(block["cache_sha256"],
                         benchmarks.file_sha256(cache_file))
        self.assertIn("wage", block["upstream"])
        self.assertNotIn("benchmark_status", card)
        # The breach lands as a checker flag, so the FLAG row shows.
        self.assertEqual(card["checker"]["verdict"], "flag")
        self.assertTrue(any(flag.get("kind") == "benchmark"
                            for flag in card["checker"]["flags"]))
        # The dispatch answer the agent read names the breach count.
        accepted = [answer for answer in fake.answers
                    if '"accepted": true' in answer]
        self.assertTrue(accepted)
        sentence = json.loads(accepted[-1])["sentence"]
        self.assertIn("1 row breaches the band", sentence)
        # The saved file is the returned card, block included.
        saved = json.loads(
            (Path(self.paths["cards_dir"]) / "wage.json")
            .read_text(encoding="utf-8"))
        self.assertEqual(saved, json.loads(json.dumps(card)))

    def test_no_cache_file_stamps_the_status_and_fetches_nothing(self):
        self.add_labor_columns()
        result, fake, session = self.run_wage()
        card = result["card"]
        self.assertNotIn("benchmark", card)
        self.assertEqual(card["benchmark_status"], "no_cache")

    def test_a_missing_sibling_column_is_named(self):
        self.add_labor_columns(drop=("lstatus",))
        write_cache(self.survey)
        result, fake, session = self.run_wage()
        card = result["card"]
        self.assertNotIn("benchmark", card)
        self.assertTrue(card["benchmark_status"]
                        .startswith("missing_columns"))
        self.assertIn("lstatus", card["benchmark_status"])


# ---------------------------------------------------------------------------
# the sweep
# ---------------------------------------------------------------------------


def labor_card(variable: str) -> dict:
    parts = cardfx.age_parts()
    parts["variable"] = variable
    parts["section"] = "labor"
    return card_mod.build_card(
        checker={"verdict": "ok", "flags": []}, **parts)


def plant(cards_dir: Path, card: dict) -> None:
    attempt = revisions.begin(cards_dir, card["variable"],
                              {"input_revision": "benchmark-test"})
    revisions.succeed(cards_dir, attempt, card)


class SweepCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.survey = root / "TST_2026_LFS"
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        self.cards_dir.mkdir(parents=True)
        self.schema = root / "schema" / "LAB"
        self.schema.mkdir(parents=True)
        (self.schema / "VAR-lstatus.md").write_text(
            "---\nbenchmarks:\n  - employment_rate\n---\n",
            encoding="utf-8")
        (self.schema / "VAR-empstat.md").write_text(
            "---\nbenchmarks:\n  - share_paid_employee\n---\n",
            encoding="utf-8")
        self.frame = labor_frame()

    def sweep(self):
        return benchmarks.sweep_section(
            self.survey, self.schema.parent, "labor",
            cards_dir=self.cards_dir, loader=lambda: self.frame)


class TestSweep(SweepCase):
    def test_a_hole_and_a_stale_block_both_land_fixed(self):
        cache_file = write_cache(self.survey, paid_wdi=90.0)
        cache = benchmarks.read_cache(cache_file)
        plant(self.cards_dir, labor_card("wage"))
        plant(self.cards_dir, labor_card("lstatus"))
        empstat, status = benchmarks.attach_if_declared(
            labor_card("empstat"), self.survey, self.cards_dir,
            self.frame, rows=["share_paid_employee"], cache=cache)
        self.assertEqual(status, "attached")
        plant(self.cards_dir, empstat)
        wage_bytes = (self.cards_dir / "wage.json").read_bytes()
        # The cache changes, so the empstat block is stale and the
        # lstatus card is a hole.
        write_cache(self.survey, employment_rate_wdi=51.0,
                    paid_wdi=95.0)
        report = self.sweep()
        self.assertEqual(report["attached"], ["lstatus"])
        self.assertEqual(report["refreshed"], ["empstat"])
        held = {card["variable"]: card
                for card in revisions.load_current(self.cards_dir)}
        self.assertEqual(
            held["lstatus"]["benchmark"]["rows"][0]["wdi"], 51.0)
        self.assertEqual(
            held["empstat"]["benchmark"]["rows"][0]["wdi"], None)
        self.assertEqual(
            held["empstat"]["benchmark"]["rows"][0]["ilostat"], 95.0)
        # The undeclared card is untouched, byte for byte.
        self.assertEqual((self.cards_dir / "wage.json").read_bytes(),
                         wage_bytes)
        # The second sweep changes nothing.
        again = self.sweep()
        self.assertEqual(again["attached"], [])
        self.assertEqual(again["refreshed"], [])

    def test_a_changed_dependency_card_makes_the_block_stale(self):
        write_cache(self.survey, paid_wdi=90.0)
        plant(self.cards_dir, labor_card("lstatus"))
        plant(self.cards_dir, labor_card("empstat"))
        first = self.sweep()
        self.assertEqual(sorted(first["attached"]),
                         ["empstat", "lstatus"])
        # A new lstatus attempt changes the coding, so the empstat
        # block that depends on lstatus is stale.
        changed = labor_card("lstatus")
        changed["logic"]["stata_block"] = "gen lstatus = 2"
        plant(self.cards_dir, changed)
        report = self.sweep()
        self.assertIn("empstat", report["refreshed"])
        # The fresh lstatus card lost its block with the retired
        # attempt, so the sweep fills that hole too.
        self.assertEqual(report["attached"], ["lstatus"])

    def test_without_a_cache_file_the_sweep_does_nothing(self):
        plant(self.cards_dir, labor_card("lstatus"))
        report = self.sweep()
        self.assertEqual(report["attached"], [])
        self.assertEqual(report["refreshed"], [])

    def test_missing_columns_land_in_the_skip_report(self):
        write_cache(self.survey)
        plant(self.cards_dir, labor_card("lstatus"))
        self.frame = self.frame.drop(columns=["weight"])
        report = self.sweep()
        self.assertEqual(report["attached"], [])
        self.assertIn("weight", report["skipped"]["lstatus"])


# ---------------------------------------------------------------------------
# the review loop wiring
# ---------------------------------------------------------------------------


class Keyboard:
    def __init__(self, answers):
        self.answers = list(answers)

    def __call__(self, prompt):
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


class ReviewSweepCase(SweepCase):
    def run_loop(self, answers, *, sweep=None, schema=None):
        lines = []
        loop = review.ReviewLoop(self.survey,
                                 cards_dir=self.cards_dir,
                                 ask=Keyboard(answers),
                                 say=lines.append,
                                 actor="the reviewer", legend={},
                                 gld_schema=schema or self.schema.parent,
                                 sweep=sweep)
        return loop.run(), lines

    def test_the_loop_prints_the_sweep_line_and_shows_the_block(self):
        write_cache(self.survey)
        plant(self.cards_dir, labor_card("lstatus"))
        result, lines = self.run_loop(["a"], sweep=lambda s: self.sweep())
        # CHANGED (2026-09-25): the mock's words for the comparison
        # ("compared", not "attached" or "refreshed"), with the count
        # of the cards that declare a rate. The fixture's rate is more
        # than the band from the cached WDI value.
        self.assertIn("flag  benchmarks: 1 of 1 labor cards compared, 1 has "
                      "a rate more than 1.5 points from the benchmark", lines)
        self.assertEqual(result["approved"], 1)
        held = revisions.load_current(self.cards_dir)[0]
        self.assertIn("benchmark", held)
        self.assertEqual(held["review"]["state"], "approved")

    def test_an_unreadable_cache_warns_and_the_loop_continues(self):
        path = benchmarks.cache_path(self.survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("this is not JSON", encoding="utf-8")
        plant(self.cards_dir, labor_card("lstatus"))
        result, lines = self.run_loop(["a"])
        # CHANGED (2026-09-25): the mock's warning (section 14.6) in
        # place of "warning: the benchmark sweep failed".
        warning = [line for line in lines
                   if line.startswith("flag  benchmarks: the comparison "
                                      "failed. The labor cards keep the "
                                      "benchmark rows that they had.")]
        self.assertTrue(warning)
        self.assertEqual(result["approved"], 1)
        self.assertNotIn("benchmark",
                         revisions.load_current(self.cards_dir)[0])


# ---------------------------------------------------------------------------
# the D6 status line
# ---------------------------------------------------------------------------


class TestStatusLine(SweepCase):
    def line(self):
        found = {"benchmarks_fetched":
                 benchmarks.cache_path(self.survey).is_file(),
                 "benchmark_states": benchmarks.card_states(
                     benchmarks.cache_path(self.survey), self.cards_dir,
                     self.schema.parent,
                     revisions.load_current(self.cards_dir))}
        return harmonize._benchmark_line(found)

    def test_every_declared_card_fresh(self):
        write_cache(self.survey, paid_wdi=90.0)
        plant(self.cards_dir, labor_card("lstatus"))
        plant(self.cards_dir, labor_card("empstat"))
        self.sweep()
        self.assertEqual(self.line(),
                         "fetched, on 2 of 2 declared cards")

    def test_a_hole_counts_as_pending_sweep(self):
        write_cache(self.survey, paid_wdi=90.0)
        plant(self.cards_dir, labor_card("lstatus"))
        plant(self.cards_dir, labor_card("empstat"))
        self.sweep()
        plant(self.cards_dir, labor_card("wage"))
        (self.schema / "VAR-wage.md").write_text(
            "---\nbenchmarks:\n  - employment_rate\n---\n",
            encoding="utf-8")
        self.assertEqual(
            self.line(),
            "fetched, on 2 of 3 declared cards (1 pending sweep)")

    def test_without_the_cache_the_line_stays_the_old_word(self):
        self.assertEqual(self.line(), "not fetched (optional)")


if __name__ == "__main__":
    unittest.main()
