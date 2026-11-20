"""A new decision on the weight or the age updates the stored benchmarks.

Owner, 2026-11-19: "Yes add that, it should be like recalculate". He asked
whether a weight that he skipped by mistake, and then approved later,
reaches the benchmark figures. It did not: each card computed its stored
benchmark once, before it showed, with the weight approved at that moment,
and recalculate ran again only the later cards that read the changed name.
Now recalculate also computes the stored benchmark of each later approved
card again, with code, after a new decision on a variable of
benchmark_tools.SHARE_INPUTS.

Every row, weight, age, code and published figure in here is INVENTED. No
test makes a model call or a network call. (W) marks a test that the new
figures arrive, (C) a test that correct work of before stays as it was.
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
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import harmonize  # noqa: E402
import plan_page  # noqa: E402
import proposal_runtime  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import stored_compare as sc  # noqa: E402
import test_compare_requests as compare_tests  # noqa: E402
import test_draft_results as tdr  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_stored_compare as tsc  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a benchmark recalculate test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


# The INVENTED lstatus frame of test_draft_results: 2,000 people aged 30 of
# weight 1,000 (900 employed, 100 unemployed, 1,000 outside the labor force),
# then 20 people aged 10 of weight 500 with no lstatus. Ours with this
# weight: unemployment rate 10.0, employment to population 45.0, labor force
# participation 50.0. The INVENTED published figures are the same, so each
# gap is 0.0.
LSTATUS, WEIGHT, AGE = tdr.LSTATUS, tdr.WEIGHT, tdr.AGE
# INVENTED new weight: each unemployed person counts 3,000. The unemployment
# rate becomes 300,000 / 1,200,000 = 25.0, a gap of 15.0 points.
NEW_WEIGHT = [3000.0 if code == 2 else weight for code, weight in zip(LSTATUS, WEIGHT)]
# INVENTED new age: 500 of the people outside the labor force are aged 10.
# The labor force participation of the people aged 15+ becomes 1,000 / 1,500
# = 66.7, a gap of 16.7 points.
NEW_AGE = list(AGE)
for _index in [index for index, code in enumerate(LSTATUS) if code == 3][:500]:
    NEW_AGE[_index] = 10
MALE = [0] * len(LSTATUS)


def identity(tag: str) -> dict:
    """An INVENTED complete approval of one column."""
    return {"survey_id": "INVENTED", "input_revision": {}, "approval_scope":
            proposal_runtime.COMPLETE_APPROVAL_SCOPE,
            "shared_payload_sha256": "a" * 64, "result_revision": tag * 64}


def cache() -> dict:
    """INVENTED ILOSTAT counts and an INVENTED WDI rate equal to ours."""
    return tdr.lstatus_cache(2024, employed=900_000, unemployed=100_000,
                             labor_force=1_000_000, population=2_000_000, wdi=10.0)


def rows(root: Path) -> dict:
    """{(source, measure): (ours, published, gap)} of the stored record."""
    stored = bt.read_record(root)[sc.STORED]
    return {(group["source"], row["key"]): (row["ours"], row["published"], row["gap"])
            for group in stored["groups"] for row in group["rows"]}


def files(root: Path) -> dict:
    """The sha256 of each file of an attempt folder."""
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.iterdir())}


class Card:
    """One INVENTED card of the end of a run, with a real attempt folder and
    a real stored benchmark (stored_compare.refresh_held)."""

    def __init__(self, test: "RecalculateCase", variable: str, *, outcome="approved",
                 stored=True, reads=()):
        self.test, self.variable, self.state = test, variable, outcome
        self.reads_names = set(reads)
        self.root = test.folder / "variables" / variable / "attempts" / "a1"
        self.root.mkdir(parents=True)
        (self.root / "result.json").write_text(json.dumps({"result_revision": "r1"}),
                                               encoding="utf-8")
        (self.root / "approval.json").write_text(json.dumps({"decision": outcome}),
                                                 encoding="utf-8")
        self.again_calls = 0
        self.rechecks = 0
        self.benchmarks = 0
        if stored:
            self.refresh()

    def refresh(self) -> bool:
        return sc.refresh(self.test.survey, None, self.root, section="LS",
                          column_loader=None)

    def again(self) -> str:
        self.again_calls += 1
        return "done"

    def recheck(self) -> str:
        self.rechecks += 1
        self.test.order.append(("recheck", self.variable))
        return "kept"

    def benchmark(self) -> bool:
        self.benchmarks += 1
        self.test.order.append(("benchmark", self.variable))
        return sc.refresh_held(self.test.survey, None, self.root, section="LS",
                               column_loader=None)

    def review(self) -> section_run.CardReview:
        return section_run.CardReview(
            self.variable, lambda: self.state, lambda: "", lambda: True, self.again,
            lambda names: bool(self.reads_names & set(names)), self.recheck,
            lambda: "same", attempt=lambda: self.root, benchmark=self.benchmark)


class RecalculateCase(unittest.TestCase):
    """A run state with the real store of approved columns and a real run
    context. The weight, the age and male are cards before lstatus."""

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.survey = Path(held.name)
        self.folder = self.survey / "Work" / "harmonization"
        self.folder.mkdir(parents=True)
        (self.folder / benchmarks.CACHE_NAME).write_text(json.dumps(cache()),
                                                         encoding="utf-8")
        bt.clear()
        self.addCleanup(bt.clear)
        self.state = section_run.RunState()
        self.state.approved.add("weight", WEIGHT, identity("1"))
        self.state.approved.add("age", AGE, identity("2"))
        self.state.approved.add("male", MALE, identity("3"))
        bt.register(bt.RunContext(survey=self.folder, folder=self.folder, country="TST",
                                  year=2024, lookups=True, opener=tsc.no_web,
                                  store=self.state.approved))
        self.requests: list[tuple] = []
        for target, name, value in (
                (bt, "card_values", lambda *_a, **_k: (lambda: list(LSTATUS))),
                (section_session.readiness_chat, "build_runner",
                 lambda *args, **_k: self.requests.append(args))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.order: list[tuple[str, str]] = []
        for name in ("weight", "age", "male"):
            self.state.reviews[name] = section_run.CardReview(
                name, lambda: "approved", lambda: "", lambda: True, lambda: "done",
                lambda _names: False, lambda: "kept",
                functools.partial(self.state.approved.identity, name))

    def add(self, card: Card) -> Card:
        self.state.reviews[card.variable] = card.review()
        return card

    def decide(self, name: str, column, tag: str) -> str:
        """A new decision on ``name`` with this column, then recalculate."""
        before = self.state.approved.identity(name)
        self.state.approved.add(name, column, identity(tag))
        return section_run.recalculate(self.state, name, before)

    def table(self) -> str:
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        section_run.benchmark_table(screen, self.state)
        return "\n".join(lines)


class TheFactBeforeTests(RecalculateCase):
    """The fact that the planner read: a card without the new step keeps
    the figures of the weight of before."""

    def test_a_card_with_no_benchmark_step_keeps_the_old_figures(self):
        card = Card(self, "lstatus")
        old = card.review()
        self.state.reviews["lstatus"] = section_run.CardReview(
            "lstatus", old.outcome, old.reason, old.has_card, old.again, old.reads,
            old.recheck, old.identity, attempt=old.attempt)
        held = files(card.root)
        self.assertEqual("done", self.decide("weight", NEW_WEIGHT, "4"))
        # (C) No benchmark step: the stored record stays, byte for byte,
        # although a computation with the new weight gives other figures.
        self.assertEqual(held, files(card.root))
        self.assertEqual((10.0, 10.0, 0.0), rows(card.root)[("WDI", "unemployment_rate")])
        self.assertTrue(card.refresh())
        self.assertEqual((25.0, 10.0, 15.0), rows(card.root)[("WDI", "unemployment_rate")])


class TheNewWeightTests(RecalculateCase):

    def test_a_new_weight_updates_the_figures_and_the_gap_flag(self):
        card = self.add(Card(self, "lstatus"))
        held = files(card.root)
        before = rows(card.root)
        self.assertEqual((10.0, 10.0, 0.0), before[("WDI", "unemployment_rate")])
        self.assertEqual((10.0, 10.0, 0.0), before[("ILOSTAT", "unemployment_rate")])
        self.assertNotIn("15.0", self.table())
        self.assertEqual("done", self.decide("weight", NEW_WEIGHT, "4"))
        # (W) The stored figures follow the new weight, and each gap of 15
        # points passes the flag.
        after = rows(card.root)
        for key in (("WDI", "unemployment_rate"), ("ILOSTAT", "unemployment_rate")):
            self.assertEqual((25.0, 10.0, 15.0), after[key])
            self.assertGreater(after[key][2], bt.GAP_FLAG_POINTS)
        # (W) The BENCHMARKS table reads the new figures, and the gap is
        # yellow.
        screen = plan_page.Screen(say=lambda _line: None)
        text = self.table()
        self.assertIn(screen.c("y", "15.0"), text)
        self.assertIn("25.0", text)
        # (W) The COMPARE block of the card shows the new figure.
        self.assertIn("25.0", "\n".join(bt.card_lines(screen, card.root, "lstatus")))
        # (C) The approval stays: no card shows again, no recheck runs, and
        # only comparison.json changed.
        self.assertEqual((0, 0, 1), (card.again_calls, card.rechecks, card.benchmarks))
        changed = {name for name, sha in files(card.root).items() if held.get(name) != sha}
        self.assertEqual({bt.COMPARISON_FILE}, changed)
        self.assertEqual("approved", self.state.reviews["lstatus"].outcome())
        # (C) No model request goes.
        self.assertEqual([], self.requests)

    def test_a_skipped_weight_that_is_approved_later_reaches_the_figures(self):
        # The case of the owner: the weight was skipped when lstatus showed,
        # so ours had no figure. The approval of the weight later fills it.
        self.state.approved.discard("weight")
        card = self.add(Card(self, "lstatus"))
        stored = bt.read_record(card.root)[sc.STORED]
        self.assertTrue(stored.get("no_weight"))
        self.assertIsNone(rows(card.root)[("WDI", "unemployment_rate")][0])
        self.assertEqual("done", self.decide("weight", WEIGHT, "4"))
        stored = bt.read_record(card.root)[sc.STORED]
        self.assertNotIn("no_weight", stored)
        self.assertEqual((10.0, 10.0, 0.0), rows(card.root)[("WDI", "unemployment_rate")])
        self.assertEqual([], self.requests)

    def test_a_new_age_works_as_a_new_weight(self):
        card = self.add(Card(self, "lstatus"))
        self.assertEqual((50.0, 50.0, 0.0),
                         rows(card.root)[("ILOSTAT", "labor_force_participation")])
        self.assertEqual("done", self.decide("age", NEW_AGE, "5"))
        # (W) The people aged 10 leave the base of the rate.
        ours, published, gap = rows(card.root)[("ILOSTAT", "labor_force_participation")]
        self.assertEqual((66.7, 50.0, 16.7), (ours, published, gap))
        self.assertGreater(gap, bt.GAP_FLAG_POINTS)
        self.assertEqual((0, 0, 1), (card.again_calls, card.rechecks, card.benchmarks))
        self.assertEqual([], self.requests)


class TheSameFiguresTests(RecalculateCase):

    def test_an_unchanged_weight_leaves_each_record_byte_for_byte(self):
        first = self.add(Card(self, "lstatus"))
        second = self.add(Card(self, "empstat"))
        held = {card.variable: files(card.root) for card in (first, second)}
        # (C) The same decision: recalculate does nothing.
        before = self.state.approved.identity("weight")
        self.assertEqual("done", section_run.recalculate(self.state, "weight", before))
        self.assertEqual((0, 0), (first.benchmarks, second.benchmarks))
        # (C) A new decision with the same column: code computes again, and
        # the same figures write nothing.
        self.assertEqual("done", self.decide("weight", WEIGHT, "6"))
        self.assertEqual((1, 1), (first.benchmarks, second.benchmarks))
        for card in (first, second):
            self.assertEqual(held[card.variable], files(card.root))
        self.assertEqual([], self.requests)

    def test_a_variable_outside_the_share_inputs_leaves_the_figures(self):
        card = self.add(Card(self, "lstatus"))
        held = files(card.root)
        # The weight in the store changes with no decision on its card, so a
        # computation would give other figures. Only a decision on male
        # follows.
        self.state.approved.add("weight", NEW_WEIGHT, identity("1"))
        self.assertEqual("done", self.decide("male", [1] * len(MALE), "7"))
        # (C) male is not a share input: no benchmark step runs.
        self.assertEqual(0, card.benchmarks)
        self.assertEqual(held, files(card.root))
        self.assertEqual([], self.requests)


class TheCardsThatStayTests(RecalculateCase):

    def test_a_card_with_no_stored_benchmark_stays_as_it_is(self):
        card = self.add(Card(self, "lstatus", stored=False))
        held = files(card.root)
        self.assertEqual("done", self.decide("weight", NEW_WEIGHT, "4"))
        # (C) The step ran and wrote no comparison.json.
        self.assertEqual(1, card.benchmarks)
        self.assertEqual(held, files(card.root))
        self.assertFalse((card.root / bt.COMPARISON_FILE).exists())

    def test_a_card_that_is_not_approved_stays_as_it_is(self):
        skipped = self.add(Card(self, "lstatus", outcome="skipped"))
        held = files(skipped.root)
        self.assertEqual("done", self.decide("weight", NEW_WEIGHT, "4"))
        self.assertEqual(0, skipped.benchmarks)
        self.assertEqual(held, files(skipped.root))

    def test_a_card_before_the_weight_is_not_a_later_card(self):
        # A card earlier in the run order than the weight is not touched.
        reviews = self.state.reviews
        card = Card(self, "lstatus")
        self.state.reviews = {"lstatus": card.review(), **reviews}
        held = files(card.root)
        self.assertEqual("done", self.decide("weight", NEW_WEIGHT, "4"))
        self.assertEqual(0, card.benchmarks)
        self.assertEqual(held, files(card.root))

    def test_a_failure_keeps_the_figures_and_the_run_goes_on(self):
        card = self.add(Card(self, "lstatus"))
        later = self.add(Card(self, "empstat"))
        held = files(card.root)

        def broken() -> bool:
            raise ValueError("INVENTED failure")

        review = self.state.reviews["lstatus"]
        self.state.reviews["lstatus"] = section_run.CardReview(
            "lstatus", review.outcome, review.reason, review.has_card, review.again,
            review.reads, review.recheck, review.identity, attempt=review.attempt,
            benchmark=broken)
        self.assertEqual("done", self.decide("weight", NEW_WEIGHT, "4"))
        self.assertEqual(held, files(card.root))
        self.assertEqual(1, later.benchmarks)


class TheRunOrderTests(RecalculateCase):

    def test_each_later_card_gets_its_step_in_run_order_after_its_recheck(self):
        first = self.add(Card(self, "lstatus", reads={"weight"}))
        second = self.add(Card(self, "empstat"))
        self.assertEqual("done", self.decide("weight", NEW_WEIGHT, "4"))
        # (W) A card that reads the weight runs again first, then its
        # stored benchmark follows the new weight. The approval of the
        # recheck stays ("kept").
        self.assertEqual([("recheck", "lstatus"), ("benchmark", "lstatus"),
                          ("benchmark", "empstat")], self.order)
        self.assertEqual((1, 1), (first.rechecks, second.benchmarks))
        self.assertEqual(0, second.rechecks)

    def test_the_end_of_input_at_a_recheck_stops_the_step(self):
        card = self.add(Card(self, "lstatus", reads={"weight"}))
        card.recheck = lambda: "end"
        self.state.reviews["lstatus"] = card.review()
        self.assertEqual("end", self.decide("weight", NEW_WEIGHT, "4"))
        self.assertEqual(0, card.benchmarks)


class TheReviewCallerTests(RecalculateCase):
    """The callers of recalculate get the step: the review question and the
    skipped list."""

    def test_a_new_weight_at_the_review_question_updates_the_figures(self):
        card = self.add(Card(self, "lstatus"))

        def again() -> str:
            self.state.approved.add("weight", NEW_WEIGHT, identity("4"))
            return "done"

        weight = self.state.reviews["weight"]
        self.state.reviews["weight"] = section_run.CardReview(
            "weight", weight.outcome, weight.reason, weight.has_card, again,
            weight.reads, weight.recheck, weight.identity)
        answers = iter(["weight", ""])
        screen = plan_page.Screen(say=lambda _line: None, plain=True,
                                  ask=lambda _prompt: next(answers, None))
        self.assertEqual("done", section_run.review_question(screen, self.state))
        self.assertEqual((25.0, 10.0, 15.0), rows(card.root)[("WDI", "unemployment_rate")])
        self.assertEqual([], self.requests)

    def test_a_skipped_weight_approved_in_the_skipped_list_updates_the_figures(self):
        self.state.approved.discard("weight")
        card = self.add(Card(self, "lstatus"))
        decision = ["skipped"]

        def again() -> str:
            self.state.approved.add("weight", NEW_WEIGHT, identity("4"))
            decision[0] = "approved"
            return "done"

        self.state.reviews["weight"] = section_run.CardReview(
            "weight", lambda: decision[0], lambda: "", lambda: True, again,
            lambda _names: False, lambda: "kept",
            functools.partial(self.state.approved.identity, "weight"))
        screen = plan_page.Screen(say=lambda _line: None, plain=True,
                                  ask=lambda _prompt: None)
        self.assertEqual("done", section_run.skipped_review(screen, self.state))
        self.assertEqual((25.0, 10.0, 15.0), rows(card.root)[("WDI", "unemployment_rate")])
        self.assertEqual([], self.requests)


# ---------------------------------------------------------------------------
# the step of a real card of a GEO run
# ---------------------------------------------------------------------------


class TheRunCardTests(unittest.TestCase):
    """The GEO run of test_section_run with a yes to the fetch, as in
    test_stored_compare.TheConversationTests. The card review of urban that
    the run builds computes its stored benchmark again with the weight of
    now. The 40 people of URBAN and their weights are INVENTED."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        bt.clear()
        self.addCleanup(bt.clear)
        opener = compare_tests.Opener(wdi={
            tsc.URBAN_WDI: [(2024, 58.0)], "SP.POP.TOTL": [(2024, 1_000_000.0)],
            "SP.POP.1564.TO": [(2024, 600_000.0)], "SP.POP.65UP.TO": [(2024, 100_000.0)]})
        self.store = tsc.Store(weight=list(tsc.URBAN_WEIGHT))

        def bind(survey, _store):
            found = bt.context_of(survey)
            if found is not None:
                found.store = self.store

        self.reviews: dict[str, section_run.CardReview] = {}
        real = section_run.CardReview

        def review(*args, **options):
            made = real(*args, **options)
            self.reviews[made.variable] = made
            return made

        for target, name, value in (
                (bt, "OPENER", opener), (bt, "bind_store", bind),
                (bt, "card_values", lambda *_a, **_k: (lambda: list(tsc.URBAN))),
                (section_run, "CardReview", review)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_urban_card_of_the_run_follows_a_new_weight(self):
        script = run_tests.Script(tokens=(31_234, 200))
        ask, lines = self.case.answers("yes", "yes", "yes", "a", "a")
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = harmonize.run(
                self.case.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="GEO"),
                section="GEO")
        self.assertEqual(0, code, "\n".join(lines))
        urban = self.reviews["urban"]
        self.assertIsNotNone(urban.benchmark)
        self.assertEqual("approved", urban.outcome())
        root = self.case.current("urban")
        key = ("WDI", "urban")
        # 26 urban people of weight 2 and 14 rural of weight 1: 52 / 66.
        self.assertEqual(round(100 * 52 / 66, 1), rows(root)[key][0])
        held = files(root)
        # (C) The same weight: the step writes nothing.
        self.assertFalse(urban.benchmark())
        self.assertEqual(held, files(root))
        # (W) A new decision on the weight: every person counts 1, so ours is
        # 26 / 40 = 65.0, a gap of 7.0 points from the INVENTED 58.0.
        weight = section_run.CardReview(
            "weight", lambda: "approved", lambda: "", lambda: True, lambda: "done",
            lambda _names: False, lambda: "kept", lambda: tuple(self.store.columns["weight"]))
        state = section_run.RunState()
        state.reviews = {"weight": weight, "urban": urban}
        before = weight.identity()
        self.store.columns["weight"] = [1.0] * len(tsc.URBAN)
        built: list[tuple] = []
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               lambda *args, **_k: built.append(args)):
            self.assertEqual("done", section_run.recalculate(state, "weight", before))
        self.assertEqual((65.0, 58.0, 7.0), rows(root)[key])
        # (C) The approval stays, on the same attempt, and no request goes.
        self.assertEqual("approved", urban.outcome())
        self.assertEqual(root, self.case.current("urban"))
        self.assertEqual([], built)
        changed = {name for name, sha in files(root).items() if held.get(name) != sha}
        self.assertEqual({bt.COMPARISON_FILE}, changed)


if __name__ == "__main__":
    unittest.main()
