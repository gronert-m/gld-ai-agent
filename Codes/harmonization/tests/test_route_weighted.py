"""The weighted counts of a route card (2026-11-21).

Owner, 2026-11-16: "the route table on number of people in numbers should
have also weighted totals". The owner chose on 2026-11-19 from the mockup
(ROUTE-WEIGHTED-MOCKUP.md): the column is "weighted count" in both tables;
only the approved weight counts, and a draft weight gives no weighted count;
the lines "people asked" and "of which answered anyway" get one weighted
count each; a card with no route table keeps the NUMBERS of before.

The tests go in both directions. A route card with an approved weight shows
the new column, and its weighted rows add up as its people rows do. A card
with no approved weight, a card with a draft weight, a card whose route
places are not in memory and a card with no route table are equal, byte for
byte, to the cards of before. The code of the branch before this change
rendered the texts in BEFORE, on the same rows.

Every row, weight, age, code and count in here is INVENTED. No test makes a
model call or a network call.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import labor_fixtures as lf  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import stored_compare as sc  # noqa: E402
from test_fixed_rules import lstatus_proposal  # noqa: E402
from test_labor_rules import LaborCase  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
import test_draft_results as tdr  # noqa: E402

N = None
NAN = lf.NAN
PAD = " " * review.CARD_LABEL
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def frame(blank_weights: int = 0, route_one: int = 9):
    """(inputs, approved columns, expected potential_lf, weight) of an
    INVENTED potential_lf frame of 54 people. The weighted share of the
    card needs 30 people with a weight. Each group has its own weight, so
    each weighted count can be checked by hand:

    route 1 (searched, not available): 9 people of weight 1,000 = 9,000
    route 2 (available, did not search): 6 people of weight 2,500 = 15,000
    route 3 (searched and available): 3 people of weight 700 = 2,100
    route 4 (neither): 12 people of weight 1,200 = 14,400
    no route fits: 6 people with a blank availability, of weight 900, and
    6 people with code 9 for the search, of weight 450 = 8,100
    template line (lstatus 3 below the labor age): 3 people of 1,500 = 4,500
    outside the universe (lstatus 1 or 2, each answered): 9 people of
    weight 4,000 = 36,000

    So "1 Yes" is 24,000, "0 No" is 16,500, "No status" 12,600, the people
    asked 53,100, "not asked" 36,000 and "of which answered anyway"
    36,000. ``blank_weights`` gives the first people of route 1 a blank
    weight, and ``route_one`` is the number of people of route 1."""
    rows = []

    def add(lstatus, age, look, avail, value, weight, times):
        rows.extend([(lstatus, age, 15, look, avail, value, weight)] * times)

    add(3, 30, 1, 2, 1, 1_000.0, route_one)
    add(3, 30, 2, 1, 1, 2_500.0, 6)
    add(3, 30, 1, 1, 0, 700.0, 3)
    add(3, 30, 2, 2, 0, 1_200.0, 12)
    add(3, 30, 1, NAN, N, 900.0, 6)
    add(3, 14, 2, 1, N, 1_500.0, 3)
    add(1, 30, 2, 1, N, 4_000.0, 6)
    add(2, 30, 1, 1, N, 4_000.0, 3)
    add(3, 30, 9, 1, N, 450.0, 6)
    names = ("lstatus", "age", "minlaborage", "look", "avail")
    columns = {name: [row[index] for row in rows] for index, name in enumerate(names)}
    approved = {name: columns.pop(name) for name in lf.APPROVED}
    weights = [row[6] for row in rows]
    weights[:blank_weights] = [None] * blank_weights
    return columns, approved, [row[5] for row in rows], weights


def copy_proposal():
    """A potential_lf proposal with no routes: a copy of the INVENTED
    column look."""
    proposal = base("potential_lf")
    proposal["sources"] = [source("look")]
    proposal["construction"]["source_id"] = "look"
    return proposal


class Store:
    """A store of approved columns: ``name in store`` and ``store.column``."""

    def __init__(self, **columns):
        self.columns = columns

    def __contains__(self, name):
        return name in self.columns

    def column(self, name):
        return self.columns.get(name)


def plain(lines):
    return [ESCAPE.sub("", line) for line in lines]


def figure(text):
    return int(text.replace(",", ""))


def numbers_rows(lines):
    """{label: (people, weighted count)} of the rows of NUMBERS under its
    head line."""
    head = next(index for index, line in enumerate(lines)
                if line.rstrip().endswith("rows  weighted count   weighted"))
    rows = {}
    for line in lines[head + 1:]:
        found = re.fullmatch(r"(.+?)\s+([\d,]+)\s+[\d.]+%\s+([\d,]+|-)\s+(?:[\d.]+%|-)",
                             line[len(PAD):])
        if found is None:
            break
        rows[found[1]] = (figure(found[2]), None if found[3] == "-" else figure(found[3]))
    return rows


def route_rows(lines):
    """(number, words, people, weighted count) of each row of the route
    table. A wrapped row adds its words to the row above."""
    start = next(index for index, line in enumerate(lines)
                 if line.startswith(PAD + "route  result"))
    header = lines[start][len(PAD):]
    cell_at = header.index("GLD ")
    rows = []
    for line in lines[start + 1:]:
        text = line[len(PAD):] if line.startswith(PAD) else ""
        found = re.fullmatch(r"(\d+|-) +(.*?) +([\d,]+)  +([\d,]+|-)", text)
        if found is not None:
            rows.append([found[1], text[7:cell_at].strip(), figure(found[3]),
                         figure(found[4])])
        elif rows and text.startswith(" " * 7) and text.strip():
            rows[-1][1] = f"{rows[-1][1]} {text[7:cell_at].strip()}".strip()
        else:
            break
    return [tuple(row) for row in rows]


def end_figure(lines, start):
    """The last figure of the first NUMBERS line that starts with ``start``
    after the label column or after a mark."""
    for line in lines:
        text = line[len(PAD):] if line.startswith(PAD) else line[review.CARD_LABEL:]
        words = text.lstrip()
        if words.startswith("flag "):
            words = words[len("flag "):]
        if words.startswith(start):
            return figure(text.split()[-1])
    raise AssertionError(f"no line starts with {start!r}")


def numbers_block(lines):
    """The lines of NUMBERS, from its label to the first flag line under
    the route table."""
    start = next(index for index, line in enumerate(lines) if line.startswith("NUMBERS"))
    table = next(index for index in range(start, len(lines))
                 if lines[index].startswith(PAD + "route  result"))
    end = next(index for index in range(table + 1, len(lines))
               if not re.match(r"^ {11}(\d+|-| ) ", lines[index]))
    return lines[start:end]


class WeightedCase(LaborCase):
    """A potential_lf card in an INVENTED run, with or without an approved
    weight."""

    def setUp(self):
        super().setUp()
        bt.clear()
        sc.clear_numbers()
        clear = getattr(executor, "clear_route_places", None)
        if clear is not None:
            clear()
            self.addCleanup(clear)
        self.addCleanup(bt.clear)
        self.addCleanup(sc.clear_numbers)

    def run_card(self, *, weight="approved", proposal=None, rows=None, name="a-1",
                 forget_places=False):
        """The plain lines of the card. ``weight`` is "approved" (the store
        of approved columns holds the weight), "draft" (only a draft weight
        exists) or "none". ``forget_places`` drops the route places, as a
        new process has none."""
        proposal = proposal or lf.potential_lf_routes()
        columns, approved, _expected, weights = rows or frame()
        root = self.labor_attempt(proposal, (columns, approved, None), name=name)
        self.result = json.loads((root / "result.json").read_text(encoding="utf-8"))
        values = self.values(proposal, columns, approved)
        if forget_places:
            executor.clear_route_places()
        store = Store(**approved, **({"weight": weights} if weight == "approved" else {}))
        found = bt.RunContext(survey=self.harmonization.parents[1], folder=self.harmonization,
                              country="XXX", year=2024, lookups=False, store=store,
                              drafts=(tdr.drafts_of(weight=weights) if weight == "draft"
                                      else None))
        bt.register(found)
        record = sc.weighted_numbers(found, proposal["variable"], lambda: values)
        sc.keep_numbers(proposal["variable"], self.result["result_revision"], record)
        self.root = root
        return plain(self.card(root))

    @staticmethod
    def values(proposal, columns, approved):
        wanted = {name: approved[name] for name in catalog.NEEDS[proposal["variable"]]}
        count = len(next(iter(columns.values())))
        before = {**columns, "hhid": [str(row) for row in range(count)],
                  "pid": [1] * count}
        run = executor.execute_variable(proposal, before, column_types=lf.TYPES,
                                        approved_columns=wanted)
        return run.result.after[proposal["variable"]]


# The NUMBERS block of the INVENTED card with the approved weight, checked by
# hand against frame(). It has the form of section 1 of the mockup.
EXPECTED = [
    "NUMBERS    universe       outside the labor force (lstatus = 3)",
    "           people asked   45                                     53,100",
    "                                          count    rows  weighted count   weighted",
    "           0 No                              15   33.3%          16,500      40.7%",
    "           1 Yes                             15   33.3%          24,000      59.3%",
    "           No status                         15   33.3%          12,600          -",
    "           The column rows counts the 15 blank rows in its total. The column",
    "           weighted leaves them out, as COMPARE does.",
    "           " + "-" * 72,
    "           not asked (outside the universe)       9              36,000",
    "             of which answered anyway             9              36,000",
    "           flag 9 people inside the labor force answered look or",
    "                avail (lstatus is not 3 or is blank). The do-file",
    "                sets them to blank.",
    "           ",
    "           route  result                      GLD potential_lf  people  weighted count",
    "           1      searched, not available     1 Yes                  9           9,000",
    "           2      available, did not search   1 Yes                  6          15,000",
    "           3      searched and available      0 No                   3           2,100",
    "           4      neither                     0 No                  12          14,400",
    "           -      outside the universe        . missing              9          36,000",
    "                  (lstatus != 3)",
    "           -      template line: age <        . missing              3           4,500",
    "                  minlaborage",
    "           -      no route fits               . missing             12           8,100",
]


class TheWeightedRouteCardTests(WeightedCase):
    """(W) A route card with an approved weight shows the weighted counts."""

    def test_the_card_has_the_column_weighted_count_in_both_tables(self):
        lines = self.run_card()
        self.assertEqual(EXPECTED, numbers_block(lines))
        # No line is wider than the card, so no text is cut.
        self.assertTrue(all(len(line) <= review.CARD_LABEL + review._TABLE_WIDTH
                            for line in numbers_block(lines)))

    def test_the_weighted_route_rows_add_up_to_the_weighted_numbers_rows(self):
        lines = self.run_card()
        numbers = numbers_rows(lines)
        table = route_rows(lines)
        routes = lf.potential_lf_routes()["construction"]["routes"]
        by_code: dict = {}
        blank = outside = 0
        for number, words, _people, weighted in table:
            if number != "-":
                code = routes[int(number) - 1]["assign"]["value"]
                by_code[code] = by_code.get(code, 0) + weighted
            elif words.startswith("outside the universe"):
                outside += weighted
            else:
                blank += weighted
        self.assertEqual({0: 16_500, 1: 24_000}, by_code)
        for label, (_people, weighted) in numbers.items():
            word = label.split()[0]
            self.assertEqual(by_code[int(word)] if word.isdigit() else blank, weighted,
                             label)
        self.assertEqual(12_600, blank)
        self.assertEqual(outside, end_figure(lines, "not asked"))

    def test_people_asked_is_the_sum_of_its_rows(self):
        lines = self.run_card()
        rows = numbers_rows(lines)
        self.assertEqual(53_100, end_figure(lines, "people asked"))
        self.assertEqual(sum(weighted for _people, weighted in rows.values()),
                         end_figure(lines, "people asked"))
        # The people column stays: 45 people asked, 15 in each row.
        self.assertEqual({"0 No": 15, "1 Yes": 15, "No status": 15},
                         {label: people for label, (people, _w) in rows.items()})
        # "of which answered anyway" is the weight of the 9 people outside
        # the universe who answered: 9 x 4,000.
        self.assertEqual(36_000, end_figure(lines, "of which answered anyway"))

    def test_a_blank_weight_adds_a_person_but_no_weight(self):
        # Route 1 has 11 people, and 2 of them have a blank weight: route 1
        # has 9 x 1,000 = 9,000, as before, and "1 Yes" has 17 people.
        lines = self.run_card(rows=frame(blank_weights=2, route_one=11))
        table = route_rows(lines)
        self.assertEqual(("1", "searched, not available", 11, 9_000), table[0])
        self.assertEqual((17, 24_000), numbers_rows(lines)["1 Yes"])
        self.assertEqual(53_100, end_figure(lines, "people asked"))
        self.assertTrue(any("2 rows have a blank weight" in line for line in lines))

    def test_a_group_with_too_few_weights_keeps_the_card_of_before(self):
        # (C) With 9 people of route 1, 2 blank weights leave 28 people with
        # a code and a weight. The weighted share needs 30, so the card has
        # no column "weighted" and no column "weighted count".
        lines = self.run_card(rows=frame(blank_weights=2))
        self.assertFalse(any("weighted count" in line for line in lines))
        self.assertTrue(any("fewer than 30 people" in line for line in lines))

    def test_the_result_revision_and_the_result_file_do_not_change(self):
        self.run_card(weight="none", name="a-1")
        before = (self.root / "result.json").read_text(encoding="utf-8")
        revision = self.result["result_revision"]
        self.run_card(weight="approved", name="a-2")
        self.assertEqual(revision, self.result["result_revision"])
        self.assertEqual(before, (self.root / "result.json").read_text(encoding="utf-8"))
        # The places stay in memory, and the file names no place.
        self.assertNotIn("place", before)


class TheCardsOfBeforeTests(WeightedCase):
    """(C) Each card that gets no weighted count is the card of before, byte
    for byte."""

    def test_a_card_with_no_approved_weight(self):
        self.assertEqual(BEFORE["none"], self.run_card(weight="none"))

    def test_a_card_with_a_draft_weight(self):
        lines = self.run_card(weight="draft")
        self.assertEqual(BEFORE["draft"], lines)
        self.assertFalse(any("weighted count" in line for line in lines))

    def test_a_card_whose_route_places_are_not_in_memory(self):
        # A new process has no route places, so the card keeps the column
        # "weighted" of before and gets no weighted count.
        lines = self.run_card(forget_places=True)
        self.assertEqual(BEFORE["approved"], lines)
        self.assertFalse(any("weighted count" in line for line in lines))

    def test_a_card_with_no_route_table(self):
        lines = self.run_card(proposal=copy_proposal())
        self.assertEqual(BEFORE["no_routes"], lines)
        self.assertFalse(any("weighted count" in line for line in lines))


class ThePlacesTests(WeightedCase):
    """The places of a route result and the counts that they must match."""

    def test_counts_that_disagree_give_no_weighted_count(self):
        self.run_card()
        diagnostics = self.result["diagnostics"]
        proposal = json.loads((self.root / "proposal.json").read_text(encoding="utf-8"))
        record = sc.numbers_of("potential_lf", self.result["result_revision"])
        missing = sum(item["rows"] for item in self.result["summary"]["distribution"]
                      if item["code"] is None)

        def weights(changed):
            return review.route_weights(self.root, "potential_lf", self.result, proposal,
                                        changed, record, missing=missing)

        self.assertIsNotNone(weights(diagnostics))
        # One person more in route 1, one person more outside the universe
        # or a blank count that differs: the places belong to another result.
        more = json.loads(json.dumps(diagnostics))
        more["route_counts"][0]["rows"] += 1
        self.assertIsNone(weights(more))
        wider = {**diagnostics, "out_of_scope_rows": diagnostics["out_of_scope_rows"] + 1}
        self.assertIsNone(weights(wider))
        self.assertIsNone(review.route_weights(
            self.root, "potential_lf", self.result, proposal, diagnostics, record,
            missing=missing + 1))
        # No attempt folder, or a record with no approved weight, gives none
        # either.
        self.assertIsNone(review.route_weights(
            None, "potential_lf", self.result, proposal, diagnostics, record,
            missing=missing))
        self.assertIsNone(review.route_weights(
            self.root, "potential_lf", self.result, proposal, diagnostics,
            {"state": sc.NUMBERS_NONE}, missing=missing))

    def test_each_execution_keeps_the_places_of_its_rows(self):
        columns, approved, _expected, _weights = frame()
        self.values(lf.potential_lf_routes(), columns, approved)
        revision = executor._result_revision(
            self.values(lf.potential_lf_routes(), columns, approved), "potential_lf")
        kept = executor.route_places("potential_lf", revision)
        # The same rows twice keep one record.
        self.assertEqual(1, len(kept))
        places = list(kept[0].places)
        self.assertEqual(54, len(places))
        self.assertEqual([0] * 9 + [1] * 6 + [2] * 3 + [3] * 12, places[:30])
        self.assertEqual([executor.PLACE_NO_ROUTE] * 6, places[30:36])
        self.assertEqual([executor.template_place(0)] * 3, places[36:39])
        self.assertEqual([executor.PLACE_OUTSIDE] * 9, places[39:48])
        self.assertEqual(tuple(range(39, 48)), kept[0].group_answered)
        # A result that is not a route result keeps no place.
        executor.clear_route_places()
        values = self.values(copy_proposal(), columns, approved)
        self.assertEqual([], executor.route_places(
            "potential_lf", executor._result_revision(values, "potential_lf")))


class TheLstatusCardTests(WeightedCase):
    """The lstatus card has a route table too."""

    def numbers(self, weight):
        # INVENTED: 20 people of route 1 (employed, weight 1,000), 10 of
        # the last route (outside the labor force, weight 2,000), and 10
        # below the labor age that the template line clears: 6 of weight
        # 500 and 4 of weight 250.
        q1 = [1] * 20 + [2] * 10 + [1] * 6 + [2] * 4
        age = [30] * 30 + [12] * 6 + [10] * 4
        weights = [1_000.0] * 20 + [2_000.0] * 10 + [500.0] * 6 + [250.0] * 4
        proposal = lstatus_proposal()
        run = executor.execute_lstatus(
            proposal, {"q1": q1, "q2": [1] * 40},
            approved_columns={"age": age, "minlaborage": [15] * 40})
        values = run.result.after["lstatus"]
        result = {"summary": review._result_summary(values),
                  "diagnostics": review._execution_diagnostics(run.display),
                  "result_revision": run.result.result_revision}
        store = Store(**({"weight": weights} if weight else {}))
        found = bt.RunContext(survey=self.harmonization.parents[1], folder=self.harmonization,
                              country="XXX", year=2024, lookups=False, store=store)
        bt.register(found)
        sc.keep_numbers("lstatus", result["result_revision"],
                        sc.weighted_numbers(found, "lstatus", lambda: values))
        root = self.harmonization / "variables" / "lstatus" / "attempts" / "a-1"
        screen = plan_page.Screen(say=lambda _line: None)
        return [PAD + line for line in plain(review._number_lines(
            screen, proposal, result, None, root=root))]

    def test_the_lstatus_route_rows_add_up(self):
        lines = self.numbers(weight=True)
        table = route_rows(lines)
        self.assertEqual([("1", 20, 20_000), ("2", 10, 20_000), ("-", 10, 4_000),
                          ("-", 0, 0)],
                         [(number, people, weighted)
                          for number, _words, people, weighted in table])
        self.assertEqual(44_000, end_figure(lines, "people asked"))
        rows = numbers_rows(lines)
        self.assertEqual(20_000, rows["Employed"][1])
        self.assertEqual(4_000, rows["No status"][1])

    def test_no_approved_weight_keeps_the_lstatus_numbers(self):
        lines = self.numbers(weight=False)
        self.assertFalse(any("weighted count" in line for line in lines))
        self.assertIn(PAD + review.ROWS_NO_WEIGHT, lines)


class TheNumbersLayoutTests(unittest.TestCase):
    """The places of the figures in NUMBERS."""

    def block(self, *, label="1 Yes", answered=4):
        record = {"state": "weighted", "codes": {0: [50, 5_000.0], 1: [30, 3_000.0]},
                  "among": 8_000.0, "no_weight_rows": 0}
        weights = review.RouteWeights(rows={}, asked=9_000.0, not_asked=2_500.0,
                                      blank=1_000.0, answered=750.0)
        lines = review._universe_numbers(
            plan_page.Screen(say=lambda _line: None), {"scope": {"applies_if": {"always": True}}},
            total=110, diagnostics={"answered_anyway_rows": answered, "out_of_scope_rows": 10},
            categories=[("0 No", 50), (label, 30)], other=0, missing=30,
            blank_label="Blank", weighted=record, codes=[0, 1], route_weights=weights)
        return plain(lines)

    def test_each_end_figure_ends_under_the_column(self):
        lines = self.block()
        head = next(line for line in lines if "weighted count" in line)
        end = head.index("weighted count") + len("weighted count")
        for start in ("rows asked", "not asked", "flag of which answered anyway",
                      "0 No", "Blank"):
            line = next(line for line in lines if line.startswith(start))
            figure_text = {"0 No": "5,000", "Blank": "1,000", "rows asked": "9,000",
                           "not asked": "2,500"}.get(start, "750")
            self.assertEqual(end, line.index(figure_text) + len(figure_text), line)

    def test_a_long_label_wraps_and_no_line_is_wider_than_the_table(self):
        label = "1 Yes, the person looked for work and could start"
        lines = self.block(label=label)
        # The line of dashes is one column wider, as it is on a card of
        # before with the widest label column.
        self.assertTrue(all(len(line) <= review._TABLE_WIDTH for line in lines
                            if set(line) != {"-"}), lines)
        start = next(index for index, line in enumerate(lines) if line.startswith("1 Yes"))
        self.assertIn("3,000", lines[start])
        # The label wraps at a word inside its column of 30, and no word is
        # cut: the two pieces give the whole label.
        first = lines[start][:30].strip()
        self.assertEqual(label, f"{first} {lines[start + 1].strip()}")


# The plain cards of before (no weighted count), rendered by the code of the
# branch before this change on the INVENTED rows of frame(): with no
# approved weight, with a draft weight, with the approved weight (this is
# the form of a card whose route places are not in memory) and the copy
# card with no route table and the approved weight.
BEFORE = {
    "none": [
        "",
        "GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE",
        "",
        "Labour (JOB) 10/11 - potential_lf",
        "",
        "WHAT       Potential labour force (7-day ref period) (GLD: 0 No, 1 Yes)",
        "",
        "------------------------------------------------------------------",
        "",
        "SOURCE     source variable kind            question                            page",
        "           look            raw answer      P1 \"Did you look for work in the    21",
        "                                           last four weeks?\"",
        "           avail           raw answer      P2 \"Could you start work within two 21",
        "                                           weeks?\"",
        "",
        "------------------------------------------------------------------",
        "",
        "UNIVERSE   outside the labor force (lstatus = 3)",
        "",
        "------------------------------------------------------------------",
        "",
        "LOGIC      questionnaire",
        "           ",
        "           1   searched, not available (1)",
        "                 * P1 = Yes, then P2 = No",
        "           ",
        "           2   available, did not search (1)",
        "                 * P1 = No, then P2 = Yes",
        "           ",
        "           3   searched and available (0)",
        "                 * P1 = Yes, then P2 = Yes",
        "           ",
        "           4   neither (0)",
        "                 * P1 = No, then P2 = No",
        "           ",
        "           otherwise   no potential labor force status",
        "           ",
        "           data",
        "           ",
        "           1   potential_lf = 1",
        "                 * look == 1 & avail == 2",
        "           ",
        "           2   potential_lf = 1",
        "                 * look == 2 & avail == 1",
        "           ",
        "           3   potential_lf = 0",
        "                 * look == 1 & avail == 1",
        "           ",
        "           4   potential_lf = 0",
        "                 * look == 2 & avail == 2",
        "           ",
        "           otherwise   potential_lf = .",
        "           ",
        "           codes used",
        "           look    1 = Yes, 2 = No",
        "           ",
        "           avail   1 = Yes, 2 = No",
        "           ",
        "           rule: 1 = searched but not available, or available but did not search; 0",
        "           = both answers known and neither case; blank when an answer is blank",
        "           template line: potential_lf is blank where age < minlaborage and age is",
        "           known",
        "           template line: potential_lf is blank where lstatus is not 3",
        "",
        "------------------------------------------------------------------",
        "",
        "NUMBERS    universe       outside the labor force (lstatus = 3)",
        "           people asked   45",
        "           0 No                              15   33.3%",
        "           1 Yes                             15   33.3%",
        "           No status                         15   33.3%",
        "           These shares count rows. No approved weight exists yet.",
        "           ---------------------------------------------",
        "           not asked (outside the universe)       9",
        "             of which answered anyway             9",
        "           flag 9 people inside the labor force answered look or",
        "                avail (lstatus is not 3 or is blank). The do-file",
        "                sets them to blank.",
        "           ",
        "           route  result                               GLD potential_lf  people",
        "           1      searched, not available              1 Yes                  9",
        "           2      available, did not search            1 Yes                  6",
        "           3      searched and available               0 No                   3",
        "           4      neither                              0 No                  12",
        "           -      outside the universe (lstatus != 3)  . missing              9",
        "           -      template line: age < minlaborage     . missing              3",
        "           -      no route fits                        . missing             12",
        "           flag 6 people said Yes to P1 but have no answer to P2",
        "           flag 6 people have no answer to P1",
        "           flag 6 in-scope rows of look (P1) hold a stored code that the code map of P1",
        "                does not list.",
        "",
        "------------------------------------------------------------------",
        "",
        "NOTES      * routes  4 from 2 questions (P1, P2)",
        "",
        "--------------------------------------------------------------------",
        "ok    Ready for your decision",
    ],
    "draft": [
        "",
        "GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE",
        "",
        "Labour (JOB) 10/11 - potential_lf",
        "",
        "WHAT       Potential labour force (7-day ref period) (GLD: 0 No, 1 Yes)",
        "",
        "------------------------------------------------------------------",
        "",
        "SOURCE     source variable kind            question                            page",
        "           look            raw answer      P1 \"Did you look for work in the    21",
        "                                           last four weeks?\"",
        "           avail           raw answer      P2 \"Could you start work within two 21",
        "                                           weeks?\"",
        "",
        "------------------------------------------------------------------",
        "",
        "UNIVERSE   outside the labor force (lstatus = 3)",
        "",
        "------------------------------------------------------------------",
        "",
        "LOGIC      questionnaire",
        "           ",
        "           1   searched, not available (1)",
        "                 * P1 = Yes, then P2 = No",
        "           ",
        "           2   available, did not search (1)",
        "                 * P1 = No, then P2 = Yes",
        "           ",
        "           3   searched and available (0)",
        "                 * P1 = Yes, then P2 = Yes",
        "           ",
        "           4   neither (0)",
        "                 * P1 = No, then P2 = No",
        "           ",
        "           otherwise   no potential labor force status",
        "           ",
        "           data",
        "           ",
        "           1   potential_lf = 1",
        "                 * look == 1 & avail == 2",
        "           ",
        "           2   potential_lf = 1",
        "                 * look == 2 & avail == 1",
        "           ",
        "           3   potential_lf = 0",
        "                 * look == 1 & avail == 1",
        "           ",
        "           4   potential_lf = 0",
        "                 * look == 2 & avail == 2",
        "           ",
        "           otherwise   potential_lf = .",
        "           ",
        "           codes used",
        "           look    1 = Yes, 2 = No",
        "           ",
        "           avail   1 = Yes, 2 = No",
        "           ",
        "           rule: 1 = searched but not available, or available but did not search; 0",
        "           = both answers known and neither case; blank when an answer is blank",
        "           template line: potential_lf is blank where age < minlaborage and age is",
        "           known",
        "           template line: potential_lf is blank where lstatus is not 3",
        "",
        "------------------------------------------------------------------",
        "",
        "NUMBERS    universe       outside the labor force (lstatus = 3)",
        "           people asked   45",
        "           0 No                              15   33.3%",
        "           1 Yes                             15   33.3%",
        "           No status                         15   33.3%",
        "           These shares count rows. No approved weight exists yet.",
        "           ---------------------------------------------",
        "           not asked (outside the universe)       9",
        "             of which answered anyway             9",
        "           flag 9 people inside the labor force answered look or",
        "                avail (lstatus is not 3 or is blank). The do-file",
        "                sets them to blank.",
        "           ",
        "           route  result                               GLD potential_lf  people",
        "           1      searched, not available              1 Yes                  9",
        "           2      available, did not search            1 Yes                  6",
        "           3      searched and available               0 No                   3",
        "           4      neither                              0 No                  12",
        "           -      outside the universe (lstatus != 3)  . missing              9",
        "           -      template line: age < minlaborage     . missing              3",
        "           -      no route fits                        . missing             12",
        "           flag 6 people said Yes to P1 but have no answer to P2",
        "           flag 6 people have no answer to P1",
        "           flag 6 in-scope rows of look (P1) hold a stored code that the code map of P1",
        "                does not list.",
        "",
        "------------------------------------------------------------------",
        "",
        "NOTES      * routes  4 from 2 questions (P1, P2)",
        "",
        "--------------------------------------------------------------------",
        "ok    Ready for your decision",
    ],
    "approved": [
        "",
        "GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE",
        "",
        "Labour (JOB) 10/11 - potential_lf",
        "",
        "WHAT       Potential labour force (7-day ref period) (GLD: 0 No, 1 Yes)",
        "",
        "------------------------------------------------------------------",
        "",
        "SOURCE     source variable kind            question                            page",
        "           look            raw answer      P1 \"Did you look for work in the    21",
        "                                           last four weeks?\"",
        "           avail           raw answer      P2 \"Could you start work within two 21",
        "                                           weeks?\"",
        "",
        "------------------------------------------------------------------",
        "",
        "UNIVERSE   outside the labor force (lstatus = 3)",
        "",
        "------------------------------------------------------------------",
        "",
        "LOGIC      questionnaire",
        "           ",
        "           1   searched, not available (1)",
        "                 * P1 = Yes, then P2 = No",
        "           ",
        "           2   available, did not search (1)",
        "                 * P1 = No, then P2 = Yes",
        "           ",
        "           3   searched and available (0)",
        "                 * P1 = Yes, then P2 = Yes",
        "           ",
        "           4   neither (0)",
        "                 * P1 = No, then P2 = No",
        "           ",
        "           otherwise   no potential labor force status",
        "           ",
        "           data",
        "           ",
        "           1   potential_lf = 1",
        "                 * look == 1 & avail == 2",
        "           ",
        "           2   potential_lf = 1",
        "                 * look == 2 & avail == 1",
        "           ",
        "           3   potential_lf = 0",
        "                 * look == 1 & avail == 1",
        "           ",
        "           4   potential_lf = 0",
        "                 * look == 2 & avail == 2",
        "           ",
        "           otherwise   potential_lf = .",
        "           ",
        "           codes used",
        "           look    1 = Yes, 2 = No",
        "           ",
        "           avail   1 = Yes, 2 = No",
        "           ",
        "           rule: 1 = searched but not available, or available but did not search; 0",
        "           = both answers known and neither case; blank when an answer is blank",
        "           template line: potential_lf is blank where age < minlaborage and age is",
        "           known",
        "           template line: potential_lf is blank where lstatus is not 3",
        "",
        "------------------------------------------------------------------",
        "",
        "NUMBERS    universe       outside the labor force (lstatus = 3)",
        "           people asked   45",
        "                                          count    rows   weighted",
        "           0 No                              15   33.3%      40.7%",
        "           1 Yes                             15   33.3%      59.3%",
        "           No status                         15   33.3%          -",
        "           The column rows counts the 15 blank rows in its total. The column",
        "           weighted leaves them out, as COMPARE does.",
        "           --------------------------------------------------------",
        "           not asked (outside the universe)       9",
        "             of which answered anyway             9",
        "           flag 9 people inside the labor force answered look or",
        "                avail (lstatus is not 3 or is blank). The do-file",
        "                sets them to blank.",
        "           ",
        "           route  result                               GLD potential_lf  people",
        "           1      searched, not available              1 Yes                  9",
        "           2      available, did not search            1 Yes                  6",
        "           3      searched and available               0 No                   3",
        "           4      neither                              0 No                  12",
        "           -      outside the universe (lstatus != 3)  . missing              9",
        "           -      template line: age < minlaborage     . missing              3",
        "           -      no route fits                        . missing             12",
        "           flag 6 people said Yes to P1 but have no answer to P2",
        "           flag 6 people have no answer to P1",
        "           flag 6 in-scope rows of look (P1) hold a stored code that the code map of P1",
        "                does not list.",
        "",
        "------------------------------------------------------------------",
        "",
        "NOTES      * routes  4 from 2 questions (P1, P2)",
        "",
        "--------------------------------------------------------------------",
        "ok    Ready for your decision",
    ],
    "no_routes": [
        "",
        "GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE",
        "",
        "Labour (JOB) 10/11 - potential_lf",
        "",
        "WHAT       Potential labour force (7-day ref period) (GLD: 0 No, 1 Yes)",
        "",
        "------------------------------------------------------------------",
        "",
        "SOURCE     source variable kind            question                            page",
        "           look            raw answer      -                                   -",
        "",
        "------------------------------------------------------------------",
        "",
        "LOGIC      copy look to potential_lf (identity)",
        "           rule: 1 = searched but not available, or available but did not search; 0",
        "           = both answers known and neither case; blank when an answer is blank",
        "           template line: potential_lf is blank where age < minlaborage and age is",
        "           known",
        "           template line: potential_lf is blank where lstatus is not 3",
        "",
        "------------------------------------------------------------------",
        "",
        "NUMBERS    universe       outside the labor force (lstatus = 3)",
        "           people asked   45",
        "                                               count    rows   weighted",
        "           0 No                                    0    0.0%       0.0%",
        "           1 Yes                                  18   40.0%      34.0%",
        "           Other values (not a GLD code)          24   53.3%      66.0%",
        "           Blank                                   3    6.7%          -",
        "           The column rows counts the 3 blank rows in its total. The column",
        "           weighted leaves them out, as COMPARE does.",
        "           -------------------------------------------------------------",
        "           not asked (outside the universe)       9",
        "             of which answered anyway             9",
        "           flag 9 people inside the labor force answered look",
        "                (lstatus is not 3 or is blank). The do-file sets",
        "                them to blank.",
        "           flag Unexpected potential_lf values: 24 rows",
        "",
        "--------------------------------------------------------------------",
        "ok    Ready for your decision",
    ],
}


if __name__ == "__main__":
    unittest.main()
