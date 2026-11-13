"""The weights of the figures next to a benchmark (2026-11-04).

Owner, 2026-11-04: "some population estimates dont use weighted when
reporting against benchmarks", then "Yes please do the weights fix adn the
spacing" and "Just do the one weighted share tool for the agents." The audit
is gld-designs/benchmark-weights/REPORT.md. The tests cover the five parts of
the build:

1. The NUMBERS block of a category card: the column "weighted".
2. A draft with no weight: no figure of ours, and shares of rows that say so.
3. The messages of a missing weight: the verdict, the code approval, a
   weight that is blank in every row and a weight that is blank in some rows.
4. The weighted share tool of the agents and the figure of "recreated".

Every row, weight, age, code and ILOSTAT figure in here is INVENTED. The
weights are unequal on purpose, so a share of rows and a weighted share
differ by many points. No test makes a model call or a network call. (C)
marks a test that no share of rows reads as a population share, (W) a test
that the weighted figure shows when the weight exists.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import draft_results as dr  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import reuse_cards  # noqa: E402
import second_look as sl  # noqa: E402
import stored_compare as sc  # noqa: E402
import test_draft_results as tdr  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a benchmark weight test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


ESCAPE = re.compile(r"\x1b\[\d+m")

# INVENTED lstatus frame of 120 people aged 30: 40 employed of weight 46,015,
# 40 unemployed of weight 3,197.5 and 40 outside the labor force of weight
# 25,165. A share of rows gives 33.3% each and an unemployment rate of 40 /
# 80 = 50.0%. The weighted counts are 1,840,600 employed, 127,900 unemployed
# and 1,006,600 outside, so the weighted unemployment rate is 127,900 /
# 1,968,500 = 6.5%, and the weighted shares are 61.9%, 4.3% and 33.8%.
LSTATUS = [1] * 40 + [2] * 40 + [3] * 40
WEIGHT = [46_015.0] * 40 + [3_197.5] * 40 + [25_165.0] * 40
AGE = [30] * 120
MINLABORAGE = [15] * 120

# INVENTED urban frame of 100 people: 40 urban of weight 3,000, 55 rural of
# weight 1,000 and 5 with a blank urban of weight 1,000. Shares of rows of
# the people asked: urban 40.0%, rural 55.0%, blank 5.0%. Weighted among the
# people with a value: urban 120,000 / 175,000 = 68.6%, rural 31.4%.
URBAN = [1] * 40 + [0] * 55 + [None] * 5
URBAN_WEIGHT = [3_000.0] * 40 + [1_000.0] * 60


def plain_screen() -> plan_page.Screen:
    return plan_page.Screen(say=lambda _line: None)


def approved(**columns) -> SimpleNamespace:
    """A store of approved columns: ``name in store`` and ``store.column``."""
    class Store:
        def __contains__(self, name):
            return name in columns

        def column(self, name):
            return columns.get(name)
    return Store()


def drafts_of(**columns) -> dr.DraftStore:
    return tdr.drafts_of(**columns)


def urban_block(record, *, other=0, blank=5):
    """The NUMBERS lines of the INVENTED urban card with this record."""
    proposal = {"scope": {"applies_if": {"always": True}}}
    lines = review._universe_numbers(
        plain_screen(), proposal, total=100, diagnostics={"answered_anyway_rows": 0},
        categories=[("0 Rural", 55), ("1 Urban", 40)], other=other, missing=blank,
        blank_label="Blank", weighted=record, codes=[0, 1])
    return [ESCAPE.sub("", line) for line in lines]


def cache_2024():
    """INVENTED ILOSTAT 2024 counts that equal the weighted frame."""
    return tdr.lstatus_cache(2024, employed=1_840_600, unemployed=127_900,
                             labor_force=1_968_500, population=2_975_100)


# ---------------------------------------------------------------------------
# 1. the NUMBERS block
# ---------------------------------------------------------------------------


class TheNumbersBlockTests(unittest.TestCase):

    def record(self, store):
        found = SimpleNamespace(store=store)
        return sc.weighted_numbers(found, "urban", lambda: URBAN)

    def test_a_weighted_card_shows_both_shares_with_plain_heads(self):
        record = self.record(approved(weight=URBAN_WEIGHT, urban=URBAN))
        self.assertEqual(sc.NUMBERS_WEIGHTED, record["state"])
        lines = urban_block(record)
        # (W) The head names the columns, and each code row has the share of
        # rows and the weighted share: 55.0 against 31.4 and 40.0 against
        # 68.6, a gap of 28.6 points.
        self.assertEqual(["count", "rows", "weighted"], lines[2].split())
        self.assertEqual(["0", "Rural", "55", "55.0%", "31.4%"], lines[3].split())
        self.assertEqual(["1", "Urban", "40", "40.0%", "68.6%"], lines[4].split())
        # (C) The blank row has no weighted share, and a line says why.
        # CHANGED (2026-11-04, check round 1): the line names the two totals
        # and the count of the blank rows, and it folds over two lines. It was
        # "The weighted shares leave out the blank rows." on one line.
        self.assertEqual(["Blank", "5", "5.0%", "-"], lines[5].split())
        self.assertEqual("The column rows counts the 5 blank rows in its total. The "
                         "column weighted leaves them out, as COMPARE does.",
                         " ".join(lines[6:8]))
        self.assertFalse(any(line.startswith(review.ROWS_LINE) for line in lines))
        # The columns line up: each "%" sits under the end of its head.
        self.assertEqual(lines[2].index("rows") + 4, lines[3].index("%") + 1)
        self.assertEqual(len(lines[2]), len(lines[3]))

    def test_no_approved_weight_keeps_the_shares_of_rows_and_says_so(self):
        record = self.record(approved(urban=URBAN))
        self.assertEqual({"state": sc.NUMBERS_NONE}, record)
        lines = urban_block(record)
        # (C) No weighted column and no head; one plain line says that the
        # shares count rows.
        self.assertEqual(["0", "Rural", "55", "55.0%"], lines[2].split())
        self.assertIn(review.ROWS_NO_WEIGHT, lines)
        self.assertEqual("These shares count rows. No approved weight exists yet.",
                         review.ROWS_NO_WEIGHT)
        self.assertFalse(any("weighted" in line for line in lines))

    def test_a_weight_blank_in_every_row_names_the_column(self):
        record = self.record(approved(weight=[None] * 100, urban=URBAN))
        self.assertEqual({"state": sc.NUMBERS_BLANK}, record)
        text = " ".join(urban_block(record)[5:])
        # (C) The one message of every screen, after the words of the rows.
        self.assertIn(f"{review.ROWS_LINE} {bt.WEIGHT_BLANK}", text)
        # CHANGED (2026-11-04, check round 1): the words also name a weight
        # of 0 or less. They were "The column weight is blank in every row".
        self.assertIn("The column weight is blank, or 0 or less, in every row", text)

    def test_a_weight_blank_in_some_rows_flags_the_count(self):
        weight = list(URBAN_WEIGHT)
        weight[0] = weight[1] = None
        record = self.record(approved(weight=weight, urban=URBAN))
        # (W) The weighted shares leave out the 2 urban people with no
        # weight: urban 114,000 / 169,000 = 67.5%.
        self.assertEqual(2, record["no_weight_rows"])
        lines = urban_block(record)
        self.assertEqual(["1", "Urban", "40", "40.0%", "67.5%"], lines[4].split())
        flag = next(line for line in lines if "blank weight" in line)
        self.assertTrue(flag.startswith(plain_screen().marks["flag"]), flag)
        self.assertIn("2 rows have a blank weight or a weight of 0 or less", flag)

    def test_a_card_with_no_record_says_that_its_shares_count_rows(self):
        lines = urban_block(review.NOT_COMPUTED_NUMBERS)
        self.assertIn(review.ROWS_NOT_COMPUTED, lines)
        # (C) A card that is not a category card (no record) has no line.
        proposal = {"scope": {"applies_if": {"always": True}}}
        plain = review._universe_numbers(
            plain_screen(), proposal, total=10, diagnostics={"answered_anyway_rows": 0},
            categories=[("positive", 10)], other=0, missing=0, blank_label="Blank")
        self.assertFalse(any(review.ROWS_LINE in line for line in plain))

    def test_the_card_reads_the_counts_that_refresh_kept_for_its_revision(self):
        sc.clear_numbers()
        self.addCleanup(sc.clear_numbers)
        record = self.record(approved(weight=URBAN_WEIGHT, urban=URBAN))
        sc.keep_numbers("urban", "r" * 64, record)
        result = {"result_revision": "r" * 64}
        self.assertEqual(record, review.weighted_numbers("urban", result))
        # (C) Another revision of the result has no weighted counts.
        self.assertEqual(review.NOT_COMPUTED_NUMBERS,
                         review.weighted_numbers("urban", {"result_revision": "s" * 64}))

    def test_other_values_take_the_rest_of_the_weight(self):
        values = [1] * 40 + [0] * 50 + [7] * 5 + [None] * 5
        record = sc.weighted_numbers(SimpleNamespace(store=approved(weight=URBAN_WEIGHT)),
                                     "urban", lambda: values)
        cells = review._weighted_cells(record, [0, 1], 5, 0)
        # INVENTED: 50,000 rural, 120,000 urban and 5,000 of code 7, of 175,000.
        self.assertEqual([28.6, 68.6], cells["codes"])
        self.assertEqual(2.9, cells["other"])
        # (C) Two rows of other values cannot split their weight.
        self.assertIsNone(review._weighted_cells(record, [0, 1], 3, 2)["other"])


# ---------------------------------------------------------------------------
# 2. a draft with no weight
# ---------------------------------------------------------------------------


class TheDraftTests(unittest.TestCase):

    def test_a_draft_with_no_weight_gives_no_figure_of_ours(self):
        drafts = drafts_of(age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        found = tdr.part("lstatus", LSTATUS, drafts, cache_2024())
        self.assertEqual(dr.NO_WEIGHT, found["weight"])
        # (C) Each figure of ours is empty: no 50.0 next to ILOSTAT 6.5.
        shares = {row["key"]: row for row in found["counts"]["shares"]}
        self.assertIsNone(shares["unemployment_rate"]["ours"])
        self.assertEqual(6.5, shares["unemployment_rate"]["ilo"])
        self.assertIsNone(found["counts"]["total"]["ours"])
        self.assertNotIn("50.0", json.dumps(found))
        self.assertEqual(dr.WORDS["no_weight"], found["ours_note"])
        # The view of the lens and the second look says why.
        view = sl.ilostat_view("lstatus", {"ilostat": found})
        self.assertTrue(view["line"].startswith("no figure of ours: the weight has no draft"))
        # (W) With the draft weight, ours is the weighted rate.
        drafts = drafts_of(weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        found = tdr.part("lstatus", LSTATUS, drafts, cache_2024())
        shares = {row["key"]: row for row in found["counts"]["shares"]}
        self.assertEqual(6.5, shares["unemployment_rate"]["ours"])
        self.assertEqual(dr.DRAFT, found["weight"])

    def test_the_before_and_after_lines_say_when_shares_count_rows(self):
        drafts = drafts_of(age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        text = sl.summary_words(dr.summary("lstatus", LSTATUS, drafts))
        # (C) The shares of rows start with plain words.
        self.assertTrue(text.startswith("shares of rows, with no weight: "), text)
        self.assertIn("33.3%", text)
        drafts = drafts_of(weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        text = sl.summary_words(dr.summary("lstatus", LSTATUS, drafts))
        # (W) With the draft weight: 61.9%, 4.3% and 33.8%, with no mark.
        self.assertNotIn("rows", text)
        for share in ("61.9%", "4.3%", "33.8%"):
            self.assertIn(share, text)

    def test_the_column_before_is_empty_for_a_draft_with_no_weight(self):
        cache = cache_2024()
        found = SimpleNamespace(year=2024, store=drafts_of(
            weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS))
        unweighted = tdr.part("lstatus", LSTATUS, drafts_of(
            age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS), cache)
        record = sc.compute(found, cache, "lstatus", lambda: LSTATUS, before=unweighted)
        # (C) No figure in "before", and its line is a flag.
        self.assertTrue(all(row["before"] is None for row in record["counts"]["rows"]))
        self.assertEqual(sc.BEFORE_NO_WEIGHT, record["before"])
        flag = plain_screen().marks["flag"]
        lines = sc.lines(plain_screen(), record)
        self.assertTrue(any(line.startswith(flag) and "no figure, because the weight"
                            in line for line in lines), lines)
        # (W) A draft with its weight fills the column.
        weighted = tdr.part("lstatus", LSTATUS, found.store, cache)
        record = sc.compute(found, cache, "lstatus", lambda: LSTATUS, before=weighted)
        self.assertEqual(sc.BEFORE_LINE, record["before"])
        self.assertEqual(1_840_600, next(row["before"] for row in record["counts"]["rows"]
                                         if row["key"] == "employed"))


# ---------------------------------------------------------------------------
# 3. the messages of a missing weight
# ---------------------------------------------------------------------------


class TheMessageTests(unittest.TestCase):
    TRIGGER = [{"kind": dr.ILOSTAT_GAP, "rows": [
        {"kind": "rate", "key": "unemployment_rate", "gap": 43.5}]}]

    def test_now_matches_comes_only_after_a_weighted_comparison(self):
        drafts = drafts_of(age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        after = {"ilostat": tdr.part("lstatus", LSTATUS, drafts, cache_2024())}
        # (C) No weight after the change: no claim of a match.
        verdict = sl.verdict(self.TRIGGER, after, outcome=sl.CHANGED, cause_kind=None)
        self.assertEqual(sl.VERDICT_NO_WEIGHT, verdict)
        self.assertNotIn("matches", verdict)
        # (C) A draft that did not compute: no claim either.
        self.assertEqual(sl.VERDICT_NOT_COMPUTED, sl.verdict(
            self.TRIGGER, {"status": dr.NOT_COMPUTED}, outcome=sl.CHANGED, cause_kind=None))
        # (W) The weighted draft equals ILOSTAT: now it matches.
        drafts = drafts_of(weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        after = {"ilostat": tdr.part("lstatus", LSTATUS, drafts, cache_2024())}
        self.assertEqual(sl.VERDICT_ALIGNED, sl.verdict(
            self.TRIGGER, after, outcome=sl.CHANGED, cause_kind=None))

    def test_code_approves_no_card_from_a_row_with_no_weighted_figure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache = cache_2024()
            found = SimpleNamespace(year=2024, store=approved(
                age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS))
            stored = sc.compute(found, cache, "lstatus", lambda: LSTATUS)
            (root / bt.COMPARISON_FILE).write_text(json.dumps(
                {"variable": "lstatus", sc.STORED: stored}), encoding="utf-8")
            # (C) No weight: the benchmark was not compared, and code says so.
            self.assertTrue(stored["no_weight"])
            self.assertEqual(reuse_cards.NO_WEIGHT_REASON,
                             reuse_cards._benchmark_reason(root, "lstatus"))
            # (W) With the approved weight the rows have ours and no gap.
            found.store = approved(weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE,
                                   lstatus=LSTATUS)
            stored = sc.compute(found, cache, "lstatus", lambda: LSTATUS)
            (root / bt.COMPARISON_FILE).write_text(json.dumps(
                {"variable": "lstatus", sc.STORED: stored}), encoding="utf-8")
            self.assertIsNone(reuse_cards._benchmark_reason(root, "lstatus"))

    def test_a_weight_blank_in_every_row_gives_one_message(self):
        blank = [None] * 120
        share, refusal = bt.card_share(approved(weight=blank, lstatus=LSTATUS),
                                       lambda: LSTATUS, "lstatus",
                                       {"codes": [2], "among": [1, 2]})
        self.assertIsNone(share)
        self.assertEqual(bt.WEIGHT_BLANK, refusal)
        drafts = drafts_of(weight=blank, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        self.assertEqual(dr.BLANK_WEIGHT, dr.summary("lstatus", LSTATUS, drafts)["weight"])
        self.assertIn(bt.WEIGHT_BLANK,
                      sl.summary_words(dr.summary("lstatus", LSTATUS, drafts)))
        self.assertIn(bt.WEIGHT_BLANK, sl.total_words(
            dr.total_check(drafts, cache_2024(), 2024, survey_year=2024)))
        # (C) The COMPARE block says the one message, with no figure of ours.
        found = SimpleNamespace(year=2024, store=approved(
            weight=blank, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS))
        stored = sc.compute(found, cache_2024(), "lstatus", lambda: LSTATUS)
        text = " ".join(sc.lines(plain_screen(), stored))
        # CHANGED (2026-11-04, check round 1): the words also name a weight
        # of 0 or less.
        self.assertIn("The column weight is blank, or 0 or less, in every row",
                      " ".join(text.split()))

    def test_a_weight_blank_in_some_rows_flags_the_count_on_compare(self):
        weight = list(WEIGHT)
        weight[0] = None
        found = SimpleNamespace(year=2024, store=approved(
            weight=weight, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS))
        stored = sc.compute(found, cache_2024(), "lstatus", lambda: LSTATUS)
        self.assertEqual(1, stored["weight_blank_rows"])
        lines = sc.lines(plain_screen(), stored)
        flag = next(line for line in lines if "blank weight" in line)
        self.assertTrue(flag.startswith(plain_screen().marks["flag"]))
        self.assertIn("1 row has a blank weight", flag)
        # (W) A weight in every row gives no such flag.
        found.store = approved(weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE,
                               lstatus=LSTATUS)
        stored = sc.compute(found, cache_2024(), "lstatus", lambda: LSTATUS)
        self.assertNotIn("weight_blank_rows", stored)
        self.assertFalse(any("blank weight" in line
                             for line in sc.lines(plain_screen(), stored)))


class TheBenchmarkTableTests(unittest.TestCase):
    """The BENCHMARKS table at the end of the run names a blank weight."""

    def table(self, weight):
        import proposal_runtime  # noqa: PLC0415
        import section_run  # noqa: PLC0415
        import test_card_screen as screens  # noqa: PLC0415

        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        folder = Path(held.name)
        (folder / "comparison.json").write_text(json.dumps({"stored": {
            "variable": "lstatus", "held": True,
            "groups": [{"source": "ILOSTAT", "year": 2024, "ids": ["INVENTED_A"],
                        "words": [], "year_flag": None, "rows": [
                            {"key": "emp", "label": "employed", "ours": 61.2,
                             "published": 60.1, "gap": 1.1}]}]}}), encoding="utf-8")
        review_item = section_run.CardReview(
            "lstatus", lambda: "approved", lambda: "", lambda: True, lambda: "done",
            lambda _names: False, lambda: "kept", lambda: None, attempt=lambda: folder)
        state = section_run.RunState()
        state.reviews["lstatus"] = review_item
        for name, values in (("weight", weight), ("age", [30] * len(weight))):
            state.approved.add(name, values, {
                "survey_id": "INVENTED", "input_revision": {}, "approval_scope":
                proposal_runtime.COMPLETE_APPROVAL_SCOPE,
                "shared_payload_sha256": "a" * 64, "result_revision": "b" * 64})
        screen, lines, _held = screens.say_screen()
        section_run.benchmark_table(screen, state)
        return " ".join(" ".join(lines).split())

    def test_a_blank_weight_gets_the_one_message_and_a_part_gets_its_count(self):
        # (C) Blank in every row: the one message, which names the column.
        text = self.table([None, None, None])
        self.assertIn("flag " + bt.WEIGHT_BLANK, text)
        self.assertNotIn("weight is missing", text)
        # (C) Blank in one row of three: a flag with the count.
        text = self.table([1.0, None, 2.0])
        self.assertIn("flag 1 row has a blank weight or a weight of 0 or less", text)
        # (W) A weight in every row: no flag of the weight.
        text = self.table([1.0, 3.0, 2.0])
        self.assertNotIn("blank weight", text)
        self.assertNotIn(bt.WEIGHT_BLANK, text)


# ---------------------------------------------------------------------------
# 4. the weighted share tool and the figure of recreated
# ---------------------------------------------------------------------------


class TheToolTests(unittest.TestCase):

    def session(self, drafts, *, lookups=True):
        found = bt.RunContext(survey=Path("/nowhere"), folder=Path("/nowhere"),
                              country="TST", year=2024, lookups=lookups, store=None,
                              drafts=drafts)
        return bt.SessionBenchmarks(found, variables=["lstatus"])

    def call(self, session, **arguments):
        reply, key = session.dispatch(bt.WEIGHTED_TOOL, arguments)
        return json.loads(reply), key

    def test_the_tool_gives_the_weighted_rate_and_names_the_weight(self):
        drafts = drafts_of(weight=WEIGHT, age=AGE, lstatus=LSTATUS)
        session = self.session(drafts)
        self.assertIn(bt.WEIGHTED_TOOL, session.offered())
        reply, key = self.call(session, variable="lstatus", among=[1, 2], age_min=15)
        # (W) The share of code 2 among 1 and 2 is the weighted rate 6.5, not
        # the row rate 50.0.
        self.assertEqual("computed", reply["status"])
        shares = {item["code"]: item["percent"] for item in reply["shares"]}
        self.assertEqual({1: 93.5, 2: 6.5}, shares)
        self.assertEqual(("weight", "the draft weight", 0),
                         (reply["weight_column"], reply["weight"], reply["blank_weight_rows"]))
        self.assertEqual("lstatus 1, 2, aged 15+, both sexes", reply["universe"])
        self.assertIsNotNone(key)

    def test_the_tool_counts_the_rows_with_a_blank_weight(self):
        weight = list(WEIGHT)
        weight[40] = None
        reply, _key = self.call(self.session(drafts_of(weight=weight, age=AGE,
                                                       lstatus=LSTATUS)),
                                variable="lstatus")
        self.assertEqual(1, reply["blank_weight_rows"])
        self.assertEqual(119, reply["people"])

    def test_with_no_weight_the_tool_gives_no_figure(self):
        reply, key = self.call(self.session(drafts_of(age=AGE, lstatus=LSTATUS)),
                               variable="lstatus", among=[1, 2])
        # (C) No share at all, and plain words.
        self.assertEqual("no_weight", reply["status"])
        self.assertNotIn("shares", reply)
        self.assertEqual(bt.NO_WEIGHT_SHARE, reply["line"])
        self.assertIsNotNone(key)
        reply, _key = self.call(self.session(drafts_of(weight=[None] * 120, age=AGE,
                                                       lstatus=LSTATUS)),
                                variable="lstatus")
        self.assertEqual(("blank_weight", bt.WEIGHT_BLANK), (reply["status"], reply["line"]))

    def test_a_variable_with_no_result_is_refused(self):
        reply, key = self.call(self.session(drafts_of(weight=WEIGHT, lstatus=LSTATUS)),
                               variable="empstat")
        self.assertEqual("refused", reply["status"])
        self.assertIn("empstat has no draft and no approved result", reply["reason"])
        self.assertIsNone(key)

    def test_the_tool_lists_no_value_of_one_person(self):
        # (C) A number (age) gives no share of its values.
        reply, key = self.call(self.session(drafts_of(weight=WEIGHT, age=AGE,
                                                      lstatus=LSTATUS)), variable="age")
        self.assertEqual("refused", reply["status"])
        self.assertIn("age is not a variable of codes", reply["reason"])
        self.assertIsNone(key)
        # (C) Each text outside the GLD codes goes into one share with no text.
        values = ["invented text a"] * 40 + [2] * 40 + ["invented text b"] * 40
        reply, _key = self.call(self.session(drafts_of(weight=WEIGHT, lstatus=values)),
                                variable="lstatus")
        self.assertNotIn("invented text", json.dumps(reply))
        self.assertIn({"code": None, "label": bt.OTHER_TEXT, "percent": 95.7},
                      reply["shares"])

    def test_the_tool_comes_with_the_lookups_only(self):
        session = self.session(drafts_of(weight=WEIGHT, lstatus=LSTATUS), lookups=False)
        self.assertNotIn(bt.WEIGHTED_TOOL, session.offered())

    def test_the_prompts_send_a_benchmark_comparison_to_the_tool(self):
        prompts = HERE.parent / "prompts"
        for name in ("section-fill.md", "card-conversation.md", "second-look.md"):
            text = " ".join((prompts / name).read_text(encoding="utf-8").split())
            with self.subTest(prompt=name):
                self.assertRegex(text, r"Compare [^.]* only (through|with a share of) "
                                       r"`weighted_shares`")
        lens = " ".join((prompts / "second-look-lens.md").read_text(encoding="utf-8").split())
        self.assertIn("its shares count rows, so never compare them with an ILOSTAT", lens)

    def test_recreated_is_computed_by_code_with_the_weight(self):
        held = sl.recreated_spec({"variable": "lstatus", "codes": [2], "among": [1, 2],
                                  "age_min": 15, "way": "Q2 = 1 among the labor force"})
        drafts = drafts_of(weight=WEIGHT, age=AGE, lstatus=LSTATUS)
        text = sl.recreated_text(drafts, held)
        # (W) The weighted 6.5%, the share in words, the weight and the way.
        self.assertEqual("6.5% lstatus 2 among 1, 2, aged 15+, both sexes, with the "
                         "draft weight. Way: Q2 = 1 among the labor force", text)
        # (C) With no weight there is no figure, and the line says why.
        text = sl.recreated_text(drafts_of(age=AGE, lstatus=LSTATUS), held)
        self.assertTrue(text.startswith("no weighted figure (the weight has no draft or "
                                        "approval)"), text)
        self.assertNotIn("50.0", text)

    def test_a_typed_figure_in_recreated_is_refused(self):
        self.assertIsNone(sl.recreated_spec("4.1% unemployed: Q2 = 1"))
        self.assertIsNone(sl.recreated_spec({"variable": "lstatus", "codes": [2],
                                             "way": "4.1% of the labor force"}))
        self.assertIsNotNone(sl.recreated_spec({"variable": "lstatus", "codes": [2],
                                                "way": "Q2 = 1 or Q4 = 1"}))
        schema = sl.keep_schema(["lstatus"])["input_schema"]["properties"][sl.RECREATED]
        self.assertEqual(["variable", "codes", "way"], schema["required"])


# ---------------------------------------------------------------------------
# 5. the rule of the shares, the words of a weight and the lines of NUMBERS
#    (Added 2026-11-04 after the first check of the build)
# ---------------------------------------------------------------------------


class TheShareRuleTests(unittest.TestCase):
    """The figure of "recreated" and weighted_shares follow one rule
    (bt.code_share_refusal): no share of a variable that is not a variable
    of codes, and no share of a typed text that is not a GLD code."""

    # INVENTED: 60 people with weights 1, 2 and 3 in turn, one rare text of
    # industry_orig, 60 person ids and the ages 20 to 79.
    WEIGHTS = [1.0 + (index % 3) for index in range(60)]
    TEXTS = ["invented farm work"] * 59 + ["invented rare job"]
    PIDS = [f"invented-{index:03d}" for index in range(60)]

    def line(self, drafts, variable, codes, **universe):
        held = sl.recreated_spec({"variable": variable, "codes": codes, **universe,
                                  "way": "an invented way"})
        self.assertIsNotNone(held)
        return sl.recreated_text(drafts, held)

    def test_recreated_gives_no_figure_for_a_variable_that_is_not_a_variable_of_codes(self):
        drafts = drafts_of(weight=self.WEIGHTS, industry_orig=self.TEXTS, pid=self.PIDS,
                           age=list(range(20, 80)), lstatus=[1] * 30 + [2] * 10 + [3] * 20)
        # (C) A typed text, a person id and one age give no figure. The line
        # of a text in the data equals the line of a text that is not.
        rare = self.line(drafts, "industry_orig", ["invented rare job"])
        absent = self.line(drafts, "industry_orig", ["invented absent job"])
        self.assertEqual(rare, absent)
        self.assertEqual("no weighted figure (industry_orig is not a variable of codes, so "
                         "code gives no share of its values). Way: an invented way", rare)
        for variable, codes in (("pid", ["invented-007"]), ("hhid", [7]), ("age", [37])):
            with self.subTest(variable=variable):
                text = self.line(drafts, variable, codes)
                self.assertTrue(text.startswith(
                    f"no weighted figure ({variable} is not a variable of codes"), text)
                self.assertNotIn("%", text)
        # (W) A variable of codes keeps its weighted figure: code 2 among 1
        # and 2 holds 10 people of weight 19 of the 40 people of weight 79
        # (a share of rows gives 25.0%).
        self.assertEqual("24.1% lstatus 2 among 1, 2, all ages, both sexes, with the draft "
                         "weight. Way: an invented way",
                         self.line(drafts, "lstatus", [2], among=[1, 2]))

    def test_a_text_that_is_not_a_gld_code_gets_no_share(self):
        values = ["invented text a"] * 40 + [2] * 40 + [3] * 40
        drafts = drafts_of(weight=WEIGHT, age=AGE, lstatus=values)
        # (C) recreated and weighted_shares refuse the typed text, in codes
        # and in among.
        text = self.line(drafts, "lstatus", ["invented text a"])
        self.assertEqual(f"no weighted figure ({bt.NOT_A_CODE.format(variable='lstatus')[:-1]})"
                         ". Way: an invented way", text)
        session = TheToolTests.session(self, drafts)
        reply = json.loads(session.dispatch(bt.WEIGHTED_TOOL, {
            "variable": "lstatus", "among": ["invented text a"]})[0])
        self.assertEqual("refused", reply["status"])
        self.assertNotIn("people", reply)
        # (W) A GLD code gives the weighted share: 127,900 / 1,134,500.
        self.assertTrue(self.line(drafts, "lstatus", [2], among=[2, 3]).startswith("11.3% "))
        self.assertIsNone(bt.code_share_refusal("lstatus", {"codes": [2], "among": [1, 2]}))
        self.assertIsNone(bt.code_share_refusal("urban", {"codes": ["1"]}))


class TheWeightWordsTests(unittest.TestCase):

    def test_a_weight_of_zero_in_every_row_is_not_called_blank_only(self):
        zero = [0.0] * 120
        share, refusal = bt.card_share(approved(weight=zero, lstatus=LSTATUS),
                                       lambda: LSTATUS, "lstatus", {"codes": [2]})
        # (C) No figure, and the words name a weight of 0.
        self.assertIsNone(share)
        self.assertEqual(bt.WEIGHT_BLANK, refusal)
        self.assertIn("blank, or 0 or less, in every row", refusal)
        found = SimpleNamespace(store=approved(weight=zero))
        self.assertEqual({"state": sc.NUMBERS_BLANK},
                         sc.weighted_numbers(found, "urban", lambda: URBAN))
        # (W) One weight above 0 in 120 rows is not the state of every row.
        self.assertFalse(bt.weight_all_blank([0.0] * 119 + [1.0]))

    def test_the_column_before_of_a_blank_weight_gives_the_one_message(self):
        cache = cache_2024()
        found = SimpleNamespace(year=2024, store=drafts_of(
            weight=WEIGHT, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS))
        blank = tdr.part("lstatus", LSTATUS, drafts_of(
            weight=[None] * 120, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS), cache)
        self.assertEqual(dr.BLANK_WEIGHT, blank["weight"])
        record = sc.compute(found, cache, "lstatus", lambda: LSTATUS, before=blank)
        # (C) No figure in "before", and its flag is the message of every
        # screen, which names the column.
        self.assertTrue(all(row["before"] is None for row in record["counts"]["rows"]))
        self.assertEqual(sc.BEFORE_BLANK, record["before"])
        lines = " ".join(" ".join(sc.lines(plain_screen(), record)).split())
        self.assertIn(f"{plain_screen().marks['flag']} before: no figure. {bt.WEIGHT_BLANK}",
                      lines)
        self.assertNotIn("the weight has no draft", lines)


class TheOtherRowsTests(unittest.TestCase):
    """INVENTED household relation frame: 10 heads of weight 5, 20 spouses
    of weight 1, 30 children of weight 2, 5 other values of weight 4 and 5
    blank rows. The weighted total of the codes is 150, so the heads have
    50 / 150 = 33.3%, the spouses 13.3%, the children 40.0% and the other
    values 20 / 150 = 13.3%."""

    VALUES = [1] * 10 + [2] * 20 + [3] * 30 + [99] * 5 + [None] * 5
    WEIGHTS = [5.0] * 10 + [1.0] * 20 + [2.0] * 30 + [4.0] * 5 + [1.0] * 5
    ROWS = [("1 Head of household", 10), ("2 Spouse", 20), ("3 Children", 30)]

    def block(self, *, other, directed, codes=(1, 2, 3)):
        record = sc.weighted_numbers(SimpleNamespace(store=approved(weight=self.WEIGHTS)),
                                     "relationharm", lambda: self.VALUES)
        lines = review._universe_numbers(
            plain_screen(), {"scope": {"applies_if": {"always": True}}}, total=70,
            diagnostics={"answered_anyway_rows": 0}, categories=self.ROWS, other=other,
            directed=directed, missing=5, blank_label="Blank", weighted=record,
            codes=list(codes))
        return [ESCAPE.sub("", line) for line in lines]

    def test_two_rows_of_other_values_get_one_line_with_their_share(self):
        lines = self.block(other=3, directed=2)
        rows = {line.split("  ")[0].strip(): line.split() for line in lines[3:8]}
        # (C) Each row of other values shows "-", and one line says why and
        # gives their share together.
        self.assertEqual("-", rows["Other values (not a GLD code)"][-1])
        self.assertEqual("-", rows["Other values (set by you)"][-1])
        text = " ".join(lines[9:])
        self.assertIn("The two rows of other values have no weighted share each, because "
                      "code cannot split their weight. Together they have 13.3%.", text)
        # (W) One row of other values shows its share, with no such line.
        lines = self.block(other=5, directed=0)
        self.assertEqual(["Other", "values", "(not", "a", "GLD", "code)", "5", "7.1%",
                          "13.3%"], lines[6].split())
        self.assertFalse(any("two rows of other values" in line for line in lines))

    def test_codes_that_do_not_match_the_rows_show_no_weighted_column(self):
        lines = self.block(other=5, directed=0, codes=(1, 2))
        # (C) No column "weighted", and the line says that the shares count
        # rows. Before, the block said that the weighted shares leave out the
        # blank rows, with no weighted share on the card.
        self.assertFalse(any(line.split() == ["count", "rows", "weighted"]
                             for line in lines))
        self.assertTrue(all(line.count("%") == 1 for line in lines[2:7]), lines)
        self.assertIn(review.ROWS_NOT_COMPUTED, lines)
        self.assertFalse(any("leaves them out" in line for line in lines))


class TheLensCountTests(unittest.TestCase):

    def view(self, weight):
        drafts = drafts_of(weight=weight, age=AGE, minlaborage=MINLABORAGE, lstatus=LSTATUS)
        record = {"variable": "lstatus", "agent": "LBR", "status": dr.DRAFT}
        dr.add_numbers(record, "lstatus", LSTATUS, drafts, year=2024, cache=cache_2024())
        return sl.result_view("lstatus", record)["ilostat"]

    def test_the_lens_gets_the_count_of_the_rows_with_a_blank_weight(self):
        # INVENTED: the weight is blank for 20 of the 40 employed rows. The
        # weighted rate is then 127,900 / 1,048,200 = 12.2, against 6.5.
        view = self.view([None] * 20 + WEIGHT[20:])
        # (C) The lens and the second look see the count next to the rows.
        self.assertEqual(20, view["weight_blank_rows"])
        self.assertEqual(bt.weight_part_words(20), view["weight_flag"])
        rates = {row["key"]: row["ours"] for row in view["rows"] if row["kind"] == "rate"}
        self.assertEqual(12.2, rates["unemployment_rate"])
        # (W) A weight in every row gives no count and the rate 6.5.
        view = self.view(WEIGHT)
        self.assertNotIn("weight_flag", view)
        rates = {row["key"]: row["ours"] for row in view["rows"] if row["kind"] == "rate"}
        self.assertEqual(6.5, rates["unemployment_rate"])


class TheLookPromptTests(unittest.TestCase):

    def test_the_second_look_names_weighted_shares_only_when_it_has_the_tool(self):
        import section_session  # noqa: PLC0415

        text = sl.LOOK_PROMPT.read_text(encoding="utf-8")
        # (C) With no benchmark context the session has no weighted_shares,
        # and its prompt does not name it. The recreated field stays.
        bare = section_session.prompt_for_tools(text, [{"name": sl.KEEP_TOOL}])
        self.assertNotIn("weighted_shares", bare)
        self.assertIn("Code computes the figure with the weight", " ".join(bare.split()))
        # (W) With the tool, the prompt says to compare only through it.
        full = section_session.prompt_for_tools(text, [bt.weighted_schema()])
        self.assertIn("Compare with ILOSTAT only through `weighted_shares`",
                      " ".join(full.split()))
        self.assertNotIn("<!--", full)


if __name__ == "__main__":
    unittest.main()
