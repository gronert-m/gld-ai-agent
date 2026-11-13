"""The head rule and the two mappings of relationharm (build D, 2026-10-02).

The owner, 2026-10-02: "So there should be one household head. Then we have
some selection mechanism and i created a skill for that... Its the spouse
thats next as household head." And: "Also i wonder why parents in law
require spouse linked and foster child? Treat them as other relatives".

Code gives each household (hhid) exactly one head after the relationharm
mapping (checker_layer.household_head). With no head, the spouse becomes the
head, or the rank-1 member when the household has no spouse. With two or
more heads, the rank-1 head stays and the other heads get 5. The rank puts
every person with a known sex and a known age before every person with a
missing sex or a missing age. Inside each group, the rank is male first, then
older, then the lowest pid. The owner, 2026-10-03: "Yes, women with age is
prioritized". The skill is skills/gld_hh_head_recode/SKILL.md.

Every household, person, code and value in here is invented. The expected
rows are written by hand. No model call happens. The Stata runs are in
test_household_head_stata_parity.py.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import checker_layer  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_checker_layer import context, finding  # noqa: E402
from test_schema_catalog import base, source, unresolved  # noqa: E402

NAN = float("nan")
RULE = checker_layer.household_head
VAR_PAGE = (schema_catalog.ROOT / "DEM" / "VAR-relationharm.md")


def heads(rel, hhid, pid, male, age, in_scope=None):
    """The values and the counts of the rule on invented columns."""
    columns = {"hhid": hhid, "pid": pid, "male": male, "age": age}
    scope = [True] * len(rel) if in_scope is None else in_scope
    return RULE(rel, columns, scope)


def relationharm_recode(column="rel") -> dict:
    """An invented relationharm recode: each source code is its GLD code."""
    proposal = base("relationharm")
    proposal["sources"] = [source(column)]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": column,
        "mapping": [{"source_codes": [code], "target": code,
                     "evidence_refs": ["e1"]} for code in range(1, 7)],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "Invented relationship codes.",
    }
    return proposal


# The invented households of the executor, the checker and the Stata tests.
# One row is one person: (hhid, pid, source code, male, age).
# a: one head (no change). b: no head, a spouse (the spouse becomes head).
# c: no head, two spouses (the male spouse). d: no head, no spouse (the
# eldest male). e: two heads, the skill's example (B stays, A gets 5).
# f: three heads (the eldest male stays). g: no head, no spouse, a missing
# age and a missing sex (the male with a known age). h: two heads of the same
# sex and age (a tie: the lowest pid stays). i: every member is missing (no
# head). j: no head, a member with no code is the eldest male (he becomes
# head). A row with no hhid never changes.
PEOPLE = [
    ("a", "a1", 1, 1, 50), ("a", "a2", 2, 0, 48), ("a", "a3", 3, 1, 20),
    ("b", "b1", 2, 0, 40), ("b", "b2", 3, 1, 60), ("b", "b3", 3, 1, 10),
    ("c", "c1", 2, 0, 50), ("c", "c2", 2, 1, 30), ("c", "c3", 2, 1, 45),
    ("d", "d1", 3, 0, 70), ("d", "d2", 5, 1, 40), ("d", "d3", 6, 1, 41),
    ("e", "eA", 1, 0, 62), ("e", "eB", 1, 1, 55), ("e", "eC", 3, 1, 28),
    ("e", "eD", 5, 0, 25),
    ("f", "f1", 1, 1, 40), ("f", "f2", 1, 1, 50), ("f", "f3", 1, 0, 70),
    ("f", "f4", 2, 0, 45),
    ("g", "g1", 3, None, 80), ("g", "g2", 3, 1, None), ("g", "g3", 3, 1, 30),
    ("h", "h2", 1, 1, 45), ("h", "h1", 1, 1, 45), ("h", "h3", 3, 0, 12),
    ("i", "i1", None, 1, 30), ("i", "i2", None, 0, 29),
    ("j", "j1", None, 1, 55), ("j", "j2", 3, 0, 30),
    (None, "z1", 3, 1, 33),
]
EXPECTED = [
    1, 2, 3,
    1, 3, 3,
    2, 2, 1,
    3, 5, 1,
    5, 1, 3, 5,
    5, 1, 5, 2,
    3, 3, 1,
    5, 1, 3,
    None, None,
    1, 3,
    3,
]
EXPECTED_COUNTS = {
    "households": 10, "no_head_households": 5, "multiple_head_households": 3,
    "new_heads": 5, "heads_to_other": 4, "tied_households": 1,
    "no_relationship_households": 1,
}


def people_columns(*, numbers=False):
    """The columns of PEOPLE: the source column rel and the four approved
    columns. ``numbers`` gives float codes and NaN, as a Stata read gives."""
    def number(value):
        return NAN if value is None else float(value)

    rel = [row[2] for row in PEOPLE]
    male = [row[3] for row in PEOPLE]
    age = [row[4] for row in PEOPLE]
    if numbers:
        rel, male, age = ([number(v) for v in rel], [number(v) for v in male],
                          [number(v) for v in age])
    approved = {"hhid": [row[0] if row[0] is not None else "" for row in PEOPLE],
                "pid": [row[1] for row in PEOPLE], "male": male, "age": age}
    return {"rel": rel}, approved


class TheRuleTests(unittest.TestCase):
    """checker_layer.household_head, one rule a test, in both directions."""

    def test_one_head_does_not_change(self):
        values, counts = heads([1, 2, 3], ["a"] * 3, ["1", "2", "3"],
                               [0, 1, 1], [30, 60, 70])
        self.assertEqual([1, 2, 3], values)
        self.assertEqual((0, 0, 0, 0), (counts["no_head_households"],
                                        counts["multiple_head_households"],
                                        counts["new_heads"], counts["heads_to_other"]))
        # The other direction: without its head, the household changes.
        values, _counts = heads([3, 2, 3], ["a"] * 3, ["1", "2", "3"],
                                [0, 1, 1], [30, 60, 70])
        self.assertEqual([3, 1, 3], values)

    def test_no_head_the_spouse_becomes_head(self):
        # An older male child does not win over the spouse.
        values, counts = heads([2, 3, 3], ["b"] * 3, ["1", "2", "3"],
                               [0, 1, 1], [40, 60, 10])
        self.assertEqual([1, 3, 3], values)
        self.assertEqual((1, 1), (counts["no_head_households"], counts["new_heads"]))
        # The other direction: with no spouse, the rank picks the older male.
        values, _counts = heads([3, 3, 3], ["b"] * 3, ["1", "2", "3"],
                                [0, 1, 1], [40, 60, 10])
        self.assertEqual([3, 1, 3], values)

    def test_no_head_two_spouses_rank_male_then_older(self):
        values, _counts = heads([2, 2, 2], ["c"] * 3, ["1", "2", "3"],
                                [0, 1, 1], [50, 30, 45])
        self.assertEqual([2, 2, 1], values)
        # The other direction: two female spouses, the older one.
        values, _counts = heads([2, 2], ["c"] * 2, ["1", "2"], [0, 0], [30, 45])
        self.assertEqual([2, 1], values)

    def test_no_head_and_no_spouse_rank_every_member(self):
        # Every member is a candidate, a non-relative (6) too, as in the skill.
        values, _counts = heads([3, 5, 6], ["d"] * 3, ["1", "2", "3"],
                                [0, 1, 1], [70, 40, 41])
        self.assertEqual([3, 5, 1], values)
        # The other direction: an older woman wins over younger women only.
        values, _counts = heads([3, 5, 6], ["d"] * 3, ["1", "2", "3"],
                                [0, 0, 0], [70, 40, 41])
        self.assertEqual([1, 5, 6], values)

    def test_two_heads_the_rank_one_head_stays_and_the_other_gets_5(self):
        # The skill's example: A (female, 62) and B (male, 55) are heads.
        values, counts = heads([1, 1, 3, 5], ["e"] * 4, ["A", "B", "C", "D"],
                               [0, 1, 1, 0], [62, 55, 28, 25])
        self.assertEqual([5, 1, 3, 5], values)
        self.assertEqual((1, 1, 0), (counts["multiple_head_households"],
                                     counts["heads_to_other"], counts["new_heads"]))
        # The other direction: two female heads, the older one stays.
        values, _counts = heads([1, 1], ["e"] * 2, ["A", "B"], [0, 0], [62, 55])
        self.assertEqual([1, 5], values)

    def test_three_heads_keep_one(self):
        values, counts = heads([1, 1, 1, 2], ["f"] * 4, ["1", "2", "3", "4"],
                               [1, 1, 0, 0], [40, 50, 70, 45])
        self.assertEqual([5, 1, 5, 2], values)
        self.assertEqual(2, counts["heads_to_other"])

    def test_a_missing_sex_or_age_ranks_last(self):
        # No head and no spouse. A person with no sex (80) and a man with no
        # age come after the man of 30.
        values, _counts = heads([3, 3, 3], ["g"] * 3, ["1", "2", "3"],
                                [None, 1, 1], [80, None, 30])
        self.assertEqual([3, 3, 1], values)
        # A missing sex ranks after a known female, NaN as None.
        values, _counts = heads([3, 3], ["g"] * 2, ["1", "2"], [0, NAN], [50, 90])
        self.assertEqual([1, 3], values)
        # Two heads: the man with no age gets 5.
        values, _counts = heads([1, 1], ["g"] * 2, ["1", "2"], [1, 1], [NAN, 20])
        self.assertEqual([5, 1], values)
        # The other direction: with every value known, the oldest wins.
        values, _counts = heads([3, 3, 3], ["g"] * 3, ["1", "2", "3"],
                                [1, 1, 1], [80, 90, 30])
        self.assertEqual([3, 1, 3], values)

    def test_a_tie_takes_the_lowest_pid_and_counts(self):
        values, counts = heads([1, 1, 3], ["h"] * 3, ["h2", "h1", "h3"],
                               [1, 1, 0], [45, 45, 12])
        self.assertEqual([5, 1, 3], values)
        self.assertEqual(1, counts["tied_households"])
        # A number pid compares as a number: 9 comes before 10.
        values, _counts = heads([1, 1], ["h"] * 2, [10, 9], [1, 1], [45, 45])
        self.assertEqual([5, 1], values)
        # Two missing ages of the same sex are a tie too.
        _values, counts = heads([3, 3], ["h"] * 2, ["1", "2"], [1, 1], [None, None])
        self.assertEqual(1, counts["tied_households"])
        # The other direction: another age is no tie.
        values, counts = heads([1, 1, 3], ["h"] * 3, ["h2", "h1", "h3"],
                               [1, 1, 0], [46, 45, 12])
        self.assertEqual(([1, 5, 3], 0), (values, counts["tied_households"]))

    def test_a_household_with_no_relationharm_gets_no_head(self):
        values, counts = heads([None, NAN], ["i"] * 2, ["1", "2"], [1, 0], [30, 29])
        self.assertEqual([None], values[:1])
        self.assertTrue(values[1] != values[1])
        self.assertEqual((1, 0, 0), (counts["no_relationship_households"],
                                     counts["no_head_households"], counts["new_heads"]))
        # The other direction: one member with a code, and the household gets
        # a head. A member with no code can be the head.
        values, counts = heads([None, 3], ["j"] * 2, ["1", "2"], [1, 0], [55, 30])
        self.assertEqual(([1, 3], 0), (values, counts["no_relationship_households"]))

    def test_a_member_outside_the_scope_is_no_candidate(self):
        values, _counts = heads([None, 3, 3], ["k"] * 3, ["1", "2", "3"],
                                [1, 1, 0], [80, 30, 40], in_scope=[False, True, True])
        self.assertEqual([None, 1, 3], values)
        # The other direction: in the scope, the eldest man is the head.
        values, _counts = heads([None, 3, 3], ["k"] * 3, ["1", "2", "3"],
                                [1, 1, 0], [80, 30, 40])
        self.assertEqual([1, 3, 3], values)

    def test_a_row_with_no_hhid_never_changes(self):
        values, counts = heads([3, 3], ["", None], ["1", "2"], [1, 1], [30, 40])
        self.assertEqual(([3, 3], 0), (values, counts["households"]))
        values, _counts = heads([3, 3], ["x", "x"], ["1", "2"], [1, 1], [30, 40])
        self.assertEqual([3, 1], values)

    def test_the_invented_households_and_only_the_heads_change(self):
        source, approved = people_columns()
        values, counts = RULE(source["rel"], approved, [True] * len(PEOPLE))
        self.assertEqual(EXPECTED, values)
        self.assertEqual(EXPECTED_COUNTS, counts)
        changed = [(old, new) for old, new in zip(source["rel"], values) if old != new]
        # Each change is a new head or a head recoded to 5.
        self.assertTrue(all(new == 1 or (old, new) == (1, 5) for old, new in changed))
        self.assertEqual(counts["new_heads"] + counts["heads_to_other"], len(changed))
        # Each household with a code has exactly one head after the rule.
        households = {}
        for row, (hhid, *_rest) in enumerate(PEOPLE):
            if hhid is not None:
                households.setdefault(hhid, []).append(values[row])
        for hhid, codes in households.items():
            with self.subTest(hhid=hhid):
                expected = 0 if all(code is None for code in codes) else 1
                self.assertEqual(expected, codes.count(1))

    # Added (2026-10-03, build D test gaps): the verifier found four rules
    # that no test held. Each test below fails on the mutant of its rule.
    # Owner, 2026-10-02: "So there should be one household head... Its the
    # spouse thats next as household head."

    def test_two_spouses_win_over_an_older_man_who_is_no_spouse(self):
        # The head comes from the spouses, also with two or more spouses.
        values, counts = heads([2, 2, 3], ["p"] * 3, ["1", "2", "3"],
                               [0, 1, 1], [50, 30, 70])
        self.assertEqual([2, 1, 3], values)
        self.assertEqual((1, 1, 0), (counts["no_head_households"], counts["new_heads"],
                                     counts["tied_households"]))
        # Three female spouses and an older man: the oldest spouse.
        values, _counts = heads([2, 2, 2, 5], ["q"] * 4, ["1", "2", "3", "4"],
                                [0, 0, 0, 1], [30, 45, 40, 80])
        self.assertEqual([2, 1, 2, 5], values)
        # The other direction: with no spouse, the older man is the head.
        values, _counts = heads([3, 3, 3], ["p"] * 3, ["1", "2", "3"],
                                [0, 1, 1], [50, 30, 70])
        self.assertEqual([3, 3, 1], values)

    def test_a_tie_with_the_lowest_pid_in_the_first_row(self):
        # The lowest pid wins a tie in each row order. The tie test above has
        # the lowest pid in a later row.
        values, counts = heads([1, 1, 3], ["r"] * 3, ["r1", "r2", "r3"],
                               [1, 1, 0], [45, 45, 12])
        self.assertEqual(([1, 5, 3], 1), (values, counts["tied_households"]))
        values, _counts = heads([1, 1], ["r"] * 2, [9, 10], [1, 1], [45, 45])
        self.assertEqual([1, 5], values)
        # No head and no spouse: two men of one age.
        values, _counts = heads([3, 3], ["r"] * 2, ["1", "2"], [1, 1], [40, 40])
        self.assertEqual([1, 3], values)
        # The other direction: the lowest pid in the last row wins too.
        values, _counts = heads([3, 3], ["r"] * 2, ["2", "1"], [1, 1], [40, 40])
        self.assertEqual([3, 1], values)

    def test_a_missing_pid_ranks_last(self):
        # Two men of one age, one with no pid: the man with a pid stays, in
        # each row order. "", None and NaN are a missing pid.
        for pid, expected in ((["", "u2"], [5, 1]), (["u2", ""], [1, 5]),
                              ([None, "u2"], [5, 1]), ([NAN, 7], [5, 1])):
            with self.subTest(pid=pid):
                values, counts = heads([1, 1], ["u"] * 2, pid, [1, 1], [45, 45])
                self.assertEqual((expected, 1), (values, counts["tied_households"]))
        # No head and no spouse: the man with a pid becomes the head.
        values, _counts = heads([3, 3], ["w"] * 2, ["", "w2"], [1, 1], [40, 40])
        self.assertEqual([3, 1], values)
        # The other direction: an older man with no pid still ranks first.
        values, _counts = heads([1, 1], ["u"] * 2, ["", "u2"], [1, 1], [46, 45])
        self.assertEqual([1, 5], values)

    def test_a_tie_after_rank_1_is_no_tied_household(self):
        # Three heads: the man ranks first. The two women of one age tie at
        # rank 2 only, so the household is not a tied household.
        values, counts = heads([1, 1, 1], ["f"] * 3, ["1", "2", "3"],
                               [1, 0, 0], [50, 40, 40])
        self.assertEqual(([1, 5, 5], 0), (values, counts["tied_households"]))
        # No head and no spouse: the eldest man, then two men of one age.
        values, counts = heads([3, 3, 3], ["d"] * 3, ["1", "2", "3"],
                               [1, 1, 1], [30, 60, 30])
        self.assertEqual(([3, 1, 3], 0), (values, counts["tied_households"]))
        # The other direction: the same tie at rank 1 counts.
        values, counts = heads([1, 1, 1], ["f"] * 3, ["1", "2", "3"],
                               [0, 0, 0], [50, 50, 40])
        self.assertEqual(([1, 5, 5], 1), (values, counts["tied_households"]))

    # Added (2026-10-03, rank fix): the owner answered a question about the
    # rank. Question: "Does a man with no age rank before a woman with an
    # age?" Owner, 2026-10-03: "Yes, women with age is prioritized". So every
    # person with a known sex and a known age ranks before every person with
    # a missing sex or a missing age. Each test below fails on the old rank,
    # which ranked the sex first and the age second.

    def test_a_woman_with_an_age_ranks_before_a_man_with_no_age(self):
        # No head and no spouse: the woman becomes the head, in each row order.
        values, counts = heads([3, 3], ["x"] * 2, ["1", "2"], [1, 0], [None, 40])
        self.assertEqual(([3, 1], 0), (values, counts["tied_households"]))
        values, _counts = heads([3, 3], ["x"] * 2, ["1", "2"], [0, 1], [40, NAN])
        self.assertEqual([1, 3], values)
        # Two heads: the woman stays and the man with no age gets 5.
        values, _counts = heads([1, 1], ["y"] * 2, ["1", "2"], [1, 0], [NAN, 35])
        self.assertEqual([5, 1], values)
        # Two spouses: the woman with an age becomes the head. The older man
        # is no spouse, so he is no candidate.
        values, _counts = heads([2, 2, 3], ["s"] * 3, ["1", "2", "3"],
                                [1, 0, 1], [None, 35, 70])
        self.assertEqual([2, 1, 3], values)
        # The other direction: with no complete person, the man with no age
        # ranks before the woman with no age.
        values, _counts = heads([3, 3], ["x"] * 2, ["1", "2"], [0, 1], [None, None])
        self.assertEqual([3, 1], values)

    def test_a_man_with_an_age_still_ranks_before_a_woman_with_an_age(self):
        # Among the persons with a known sex and age, the rank is male first.
        # A man with no age is in the household too, and he ranks last.
        values, _counts = heads([3, 3, 3], ["k"] * 3, ["1", "2", "3"],
                                [1, 0, 1], [None, 50, 30])
        self.assertEqual([3, 3, 1], values)
        # Two heads: the man of 30 stays, the older woman gets 5.
        values, _counts = heads([1, 1], ["k"] * 2, ["1", "2"], [0, 1], [50, 30])
        self.assertEqual([5, 1], values)
        # The other direction: without the man of 30, the woman of 50 ranks
        # before the man with no age.
        values, _counts = heads([3, 3], ["k"] * 2, ["1", "2"], [1, 0], [None, 50])
        self.assertEqual([3, 1], values)

    def test_a_woman_with_an_age_ranks_before_a_person_with_a_missing_sex(self):
        # A person with no sex (80), a man with no age and a woman of 40:
        # the woman is the only complete person, so she becomes the head.
        values, _counts = heads([3, 3, 3], ["n"] * 3, ["1", "2", "3"],
                                [None, 1, 0], [80, None, 40])
        self.assertEqual([3, 3, 1], values)
        # Two heads: the woman stays and the person with no sex gets 5.
        values, _counts = heads([1, 1], ["n"] * 2, ["1", "2"], [NAN, 0], [80, 40])
        self.assertEqual([5, 1], values)
        # The other direction: with no complete person, the man with no age
        # ranks before the person with no sex, because a known age alone
        # does not make a person complete.
        values, _counts = heads([3, 3], ["o"] * 2, ["1", "2"], [None, 1], [80, None])
        self.assertEqual([3, 1], values)

    def test_two_incomplete_persons_order_by_sex_then_age_then_pid(self):
        # A complete woman of 20 ranks before every incomplete person.
        values, _counts = heads([3, 3, 3, 3], ["m"] * 4, ["1", "2", "3", "4"],
                                [1, None, 0, 0], [None, 90, None, 20])
        self.assertEqual([3, 3, 3, 1], values)
        # Among the incomplete persons: male first, then female, then a
        # missing sex. The man and the woman have no age.
        for male, age, expected in (([None, 0], [90, None], [3, 1]),
                                    ([0, 1], [None, None], [3, 1]),
                                    ([None, None], [30, 50], [3, 1]),
                                    ([None, None], [None, 50], [3, 1]),
                                    ([1, 1], [None, None], [1, 3])):
            with self.subTest(male=male, age=age):
                values, _counts = heads([3, 3], ["m"] * 2, ["1", "2"], male, age)
                self.assertEqual(expected, values)
        # Two incomplete men with no age tie, and the lowest pid wins.
        values, counts = heads([3, 3], ["m"] * 2, ["2", "1"], [1, 1], [None, NAN])
        self.assertEqual(([3, 1], 1), (values, counts["tied_households"]))

    def test_a_tie_with_the_new_rank(self):
        # Two women of 40 and a man with no age: the women tie at rank 1,
        # and the lowest pid wins.
        values, counts = heads([3, 3, 3], ["t"] * 3, ["t2", "t1", "t3"],
                               [0, 0, 1], [40, 40, None])
        self.assertEqual(([3, 1, 3], 1), (values, counts["tied_households"]))
        # Two men with no age and a woman of 40: the woman ranks first, so
        # the two men tie at rank 2 only, and the household is no tie.
        values, counts = heads([1, 1, 1], ["v"] * 3, ["v1", "v2", "v3"],
                               [1, 1, 0], [None, None, 40])
        self.assertEqual(([5, 5, 1], 0), (values, counts["tied_households"]))
        # The other direction: women of 41 and 40 are no tie.
        values, counts = heads([3, 3, 3], ["t"] * 3, ["t2", "t1", "t3"],
                               [0, 0, 1], [41, 40, None])
        self.assertEqual(([1, 3, 3], 0), (values, counts["tied_households"]))

    def test_the_inputs_do_not_change_and_bad_inputs_raise(self):
        source, approved = people_columns()
        held = copy.deepcopy((source, approved))
        RULE(source["rel"], approved, [True] * len(PEOPLE))
        self.assertEqual(held, (source, approved))
        with self.assertRaises(ValueError):
            RULE([1], {"hhid": ["a"], "pid": ["1"], "male": [1]}, [True])
        with self.assertRaises(ValueError):
            RULE([1, 2], {"hhid": ["a"], "pid": ["1"], "male": [1], "age": [1]},
                 [True, True])


class TheExecutorTests(unittest.TestCase):
    """execute_variable runs the rule for relationharm only."""

    def run_people(self, proposal=None, approved=None):
        source, columns = people_columns()
        return executor.execute_variable(
            proposal or relationharm_recode(), source,
            column_types={"rel": "numeric"},
            approved_columns=columns if approved is None else approved)

    def test_the_recode_gets_the_rule_and_its_counts(self):
        execution = self.run_people()
        self.assertEqual(EXPECTED, execution.result.after["relationharm"])
        self.assertEqual(EXPECTED_COUNTS, execution.display["household_head"])

    def test_the_rule_needs_the_approved_columns(self):
        _source, columns = people_columns()
        for name in checker_layer.HEAD_INPUTS:
            with self.subTest(name=name):
                fewer = {key: value for key, value in columns.items() if key != name}
                with self.assertRaisesRegex(executor.ProposalExecutionError,
                                            "head rule needs the approved " + name):
                    self.run_people(approved=fewer)
        # A raw column with the name is not an input of the rule.
        source, columns = people_columns()
        with self.assertRaisesRegex(executor.ProposalExecutionError, "approved hhid"):
            executor.execute_variable(
                relationharm_recode(), {**source, "hhid": columns["hhid"]},
                column_types={"rel": "numeric"},
                approved_columns={k: v for k, v in columns.items() if k != "hhid"})

    def test_an_unresolved_proposal_and_another_variable_get_no_rule(self):
        execution = executor.execute_variable(
            unresolved("relationharm"), {"raw_value": [1.0, 3.0]},
            column_types={"raw_value": "numeric"})
        self.assertEqual([None, None], execution.result.after["relationharm"])
        self.assertNotIn("household_head", execution.display)
        other = card_tests.copy_proposal("relationcs", "rel", "identity")
        execution = executor.execute_variable(other, {"rel": [3.0, 3.0]},
                                              column_types={"rel": "numeric"})
        self.assertEqual([3.0, 3.0], execution.result.after["relationcs"])
        self.assertNotIn("household_head", execution.display)

    def test_the_result_revision_changes_only_when_a_head_changes(self):
        # A saved approval of before keeps its revision when every household
        # has one head, and gets "the approved result changed" otherwise.
        columns = {"hhid": ["a", "a"], "pid": ["1", "2"], "male": [1, 0], "age": [40, 38]}
        types = {"rel": "numeric"}
        one = executor.execute_variable(relationharm_recode(), {"rel": [1.0, 2.0]},
                                        column_types=types, approved_columns=columns)
        self.assertEqual(executor._result_revision([1, 2], "relationharm"),
                         one.result.result_revision)
        none = executor.execute_variable(relationharm_recode(), {"rel": [3.0, 2.0]},
                                         column_types=types, approved_columns=columns)
        self.assertNotEqual(executor._result_revision([3, 2], "relationharm"),
                            none.result.result_revision)


class TheParentTests(unittest.TestCase):
    """relationharm waits for the approved inputs of the rule."""

    def test_the_inputs_of_the_rule_are_parents(self):
        self.assertEqual(set(checker_layer.HEAD_INPUTS),
                         set(schema_catalog.NEEDS["relationharm"]))
        store = approved_columns.ApprovedColumns()
        self.assertEqual(["hhid", "pid", "age", "male"],
                         store.missing("relationharm", relationharm_recode()))
        # The other direction: relationcs needs none of them.
        self.assertEqual([], store.missing("relationcs", None))


class TheCheckerTests(unittest.TestCase):
    """The head check and the replay of an outside executor."""

    def check(self, values, **extras):
        source, columns = people_columns()
        after = {**source, **columns, "relationharm": values}
        ctx = context(len(values), approved_columns=sorted(columns), **extras)
        return checker_layer.check_result("relationharm", dict(source), after,
                                          proposal=relationharm_recode(), context=ctx)

    # CHANGED (2026-10-27, check audit): a household with two heads or no
    # head gives review with its count, and the test asserted "fail" (item
    # CF-09, owner: "checks flag, never block"). Both directions stay.
    def test_the_result_of_the_rule_passes_and_two_heads_give_a_review(self):
        found = finding(self.check(list(EXPECTED)), "household_heads")
        self.assertEqual(("pass", 0, 1), (found["status"],
                                          found["metrics"]["affected_households"],
                                          found["metrics"]["no_relationship_households"]))
        wrong = list(EXPECTED)
        wrong[12] = 1  # household e gets two heads again
        found = finding(self.check(wrong), "household_heads")
        self.assertEqual(("review", 1), (found["status"],
                                         found["metrics"]["affected_households"]))
        wrong = list(EXPECTED)
        wrong[3] = 2  # household b has no head
        self.assertEqual("review", finding(self.check(wrong), "household_heads")["status"])

    def test_the_outside_replay_applies_the_rule(self):
        source, _columns = people_columns()
        found = finding(self.check(list(EXPECTED), outside_executor=True), "mapping")
        self.assertEqual(("pass", 0), (found["status"], found["metrics"]["affected_rows"]))
        # The recode without the rule differs in 9 rows.
        found = finding(self.check(list(source["rel"]), outside_executor=True), "mapping")
        self.assertEqual(("fail", 9), (found["status"], found["metrics"]["affected_rows"]))

    def test_the_outside_replay_needs_the_approved_inputs(self):
        source, columns = people_columns()
        after = {**source, **columns, "relationharm": list(EXPECTED)}
        ctx = context(len(EXPECTED), approved_columns=["hhid", "pid", "male"],
                      outside_executor=True)
        report = checker_layer.check_result("relationharm", dict(source), after,
                                            proposal=relationharm_recode(), context=ctx)
        self.assertEqual("blocked", finding(report, "mapping")["status"])


class TheCardTests(unittest.TestCase):
    """The NUMBERS lines, the NOTES line and result.json of the card."""

    def setUp(self):
        self.case = card_tests.VariableCardTests("test_approve_saves_the_complete_result_scope")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def attempt(self, region, *, male=(1, 0, 1, 0, 1), age=(40, 38, 30, 28, 50),
                name="h-1"):
        before = {**card_tests.columns(), "Region": list(region)}
        approved = {"hhid": [1, 1, 2, 2, 3], "pid": [1, 2, 1, 2, 1],
                    "male": list(male), "age": list(age)}
        return self.case.attempt(self.case.relationharm_recode(), name=name,
                                 before=before, approved=approved)

    def numbers(self, root):
        lines = self.case.card(root)
        start = next(i for i, line in enumerate(lines) if line.startswith("NUMBERS"))
        return lines, [line[11:] for line in lines[start:start + 7]]

    def test_one_count_a_line_and_two_flags(self):
        # Household 1: two heads of the same sex and age (a tie). Household
        # 2: no head and no spouse. Household 3: no relationharm value.
        root = self.attempt((1.0, 1.0, 3.0, 3.0, 99.0), male=(1, 1, 1, 0, 1),
                            age=(40, 40, 30, 28, 50))
        lines, head = self.numbers(root)
        # The fixture is no rotation panel, so the first label stays
        # "households (distinct hhid)". A rotation panel names its time part
        # (test_rotation_panel.TheHeadLabelTests).
        self.assertEqual([
            "households (distinct hhid)                       3",
            "households with no head before the rule          1",
            "households with two or more heads before         1",
            "people who became head                           1",
            "heads recoded to 5 (other relatives)             1",
            "flag tied households (lowest pid chosen): 1",
            "flag households with no relationharm value: 1",
        ], head)
        # CHANGED (2026-10-03, landing of the household head build on the card
        # build): the universe of NUMBERS is two fact lines (the universe,
        # then the people asked), in place of one "universe: " line. The test
        # still asserts that the universe follows the 7 head lines at once,
        # and it now asserts the line after it too. Owner, 2026-10-02: "Card
        # universe line two lines yes".
        # CHANGED (2026-10-03, household list): one line names
        # household-heads.csv and counts its rows. It comes right after the
        # 7 head lines, so the universe line moves from at + 7 to at + 8 and
        # the people asked line from at + 8 to at + 9. The test now also
        # asserts the file line. Owner, 2026-10-03: "the household id should
        # he stored somewhere but not in the output bec its too long but if i
        # pull it up i should be able to see the hhid."
        at = lines.index(next(line for line in lines if line.startswith("NUMBERS")))
        self.assertEqual("people listed in household-heads.csv             4",
                         lines[at + 7].strip())
        self.assertEqual("universe       everyone", lines[at + 8].strip())
        self.assertTrue(lines[at + 9].lstrip().startswith("people asked "))
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        tag, rest = review.HEAD_RULE_NOTE.split(": ", 1)
        notes = [line for line in lines if line.startswith("NOTES")]
        # CHANGED (2026-11-04, card spacing): the note wraps at 72 columns
        # after its bullet, so the test reads the NOTES line and the lines
        # under it, with one space between two words. The note was one line.
        # Owner, 2026-11-04: "Need more white space in that card. Its all
        # packed text."
        self.assertEqual(1, len(notes))
        start = lines.index(notes[0])
        end = next(index for index in range(start + 1, len(lines))
                   if not lines[index].strip())
        self.assertEqual(f"NOTES * {tag} {rest}", " ".join(" ".join(lines[start:end]).split()))
        self.assertTrue(all(len(line) <= review.CARD_LABEL + review.BLOCK_TEXT_WIDTH
                            for line in lines[start:end]))
        self.assertLessEqual(len(review.HEAD_RULE_NOTE),
                             review.LINE_LIMIT - review.CARD_LABEL - 4)
        saved = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual({"households": 3, "no_head_households": 1,
                          "multiple_head_households": 1, "new_heads": 1,
                          "heads_to_other": 1, "tied_households": 1,
                          "no_relationship_households": 1},
                         saved["diagnostics"]["household_head"])

    def test_zero_counts_have_no_flag(self):
        root = self.attempt((1.0, 2.0, 1.0, 3.0, 1.0))
        lines, head = self.numbers(root)
        self.assertEqual("tied households (lowest pid chosen)              0", head[5])
        self.assertEqual("households with no relationharm value            0", head[6])
        self.assertFalse(any(line.lstrip().startswith("flag") for line in head))

    def test_result_json_counts_are_checked(self):
        root = self.attempt((1.0, 2.0, 1.0, 3.0, 1.0))
        good = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual("review", review.inspect_attempt(root).next_action)
        self.assertEqual(good, review._read_variable_result(root, good, "relationharm"))
        broken = []
        for name, value in (("new_heads", 2), ("extra", 0), ("tied_households", -1),
                            ("multiple_head_households", 1),
                            ("no_relationship_households", 4),
                            ("heads_to_other", 1.5)):
            bad = copy.deepcopy(good)
            bad["diagnostics"]["household_head"][name] = value
            broken.append(bad)
        bad = copy.deepcopy(good)
        del bad["diagnostics"]["household_head"]["tied_households"]
        broken.append(bad)
        for bad in broken:
            with self.subTest(counts=bad["diagnostics"]["household_head"]):
                with self.assertRaisesRegex(review.ProposalReviewError,
                                            "valid household head counts"):
                    review._read_variable_result(root, bad, "relationharm")
        # A result saved before the rule has no counts. It still reads, and
        # its card has no head lines.
        # CHANGED (2026-10-03, household list): a new result also holds the
        # summary before the rule (household_head_before), and a result
        # saved before the rule has none. So the old result of this test
        # loses that key too. Before, deleting household_head alone gave an
        # old result. Each assertion stays. A summary before the rule with
        # no head counts is refused (test_household_list.py). Owner,
        # 2026-10-03: "I thinks its better to present it like that before
        # the code and after the code".
        old = copy.deepcopy(good)
        del old["diagnostics"]["household_head"]
        del old["diagnostics"]["household_head_before"]
        self.assertEqual(old, review._read_variable_result(root, old, "relationharm"))
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        self.assertEqual([], review._head_number_lines(screen, old["diagnostics"]))
        # Head counts on another variable are refused.
        self.assertRaises(review.ProposalReviewError, review._check_household_head,
                          {"household_head": good["diagnostics"]["household_head"]},
                          card_tests.copy_proposal("relationcs", "Region", "identity"))
        # A new relationharm result must hold the counts.
        self.assertRaises(review.ProposalReviewError, review._check_household_head,
                          {}, self.case.relationharm_recode(), required=True)

    def test_the_save_of_a_new_result_needs_the_head_counts(self):
        # Added (2026-10-03, build D test gaps): persist_checked_attempt
        # refuses a new relationharm result with no head counts, and it
        # writes no file. Owner, 2026-10-02: "So there should be one
        # household head." A result of before the rule still reads
        # (test_result_json_counts_are_checked).
        real = review.persist_checked_attempt

        def no_counts(root, checked, *, execution_display=None, **others):
            display = {key: value for key, value in execution_display.items()
                       if key != "household_head"}
            return real(root, checked, execution_display=display, **others)

        region = (1.0, 2.0, 1.0, 3.0, 1.0)
        with mock.patch.object(review, "persist_checked_attempt", no_counts):
            with self.assertRaisesRegex(review.ProposalReviewError,
                                        "valid household head counts"):
                self.attempt(region, name="h-2")
        root = (self.case.harmonization / "variables" / "relationharm"
                / "attempts" / "h-2")
        for name in (review.RENDERED_BLOCK, review.RESULT_RECORD,
                     review.CHECKER_RECORD):
            self.assertFalse((root / name).exists(), name)
        # The other direction: with the counts, the same result is saved.
        root = self.attempt(region, name="h-3")
        saved = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual(3, saved["diagnostics"]["household_head"]["households"])


class TheMappingTextTests(unittest.TestCase):
    """The texts that the agent reads state the owner's two mappings and the
    head rule. Owner: "Treat them as other relatives"."""

    def contract(self):
        return json.loads((schema_catalog.ROOT / "contract schema"
                           / "contract_relationharm.json").read_text())

    def requirements(self):
        return {item["id"]: item for item in
                self.contract()["x-gld"]["semantic_requirements"]}

    def test_a_parent_in_law_and_a_foster_child_get_5_and_a_parent_gets_4(self):
        found = self.requirements()
        self.assertIn("the head's own parents to 4", found["relationship_groups"]["statement"])
        statement = found["other_relatives"]["statement"]
        self.assertIn("Map a parent-in-law (a parent of the spouse) and a foster "
                      "child to 5 (other relatives).", statement)
        self.assertIn("Treat them as other relatives", statement)
        self.assertEqual("User decision", found["other_relatives"]["source_heading"])
        policy = json.loads((schema_catalog.ROOT / "schema-policies.json")
                            .read_text())["relationharm"]
        # CHANGED (2026-10-27, the card agent): the contract adds the
        # requirement best_source after the requirements of the policy. It
        # asserted that the two lists are equal.
        self.assertEqual([*policy["requirements"],
                          schema_catalog.BEST_SOURCE_REQUIREMENT],
                         self.contract()["x-gld"]["semantic_requirements"])
        # The other direction: no text keeps the rule of the linking spouse.
        text = json.dumps(self.contract()["x-gld"]["semantic_requirements"])
        self.assertNotIn("only when the linking spouse", text)
        self.assertNotIn("parents-in-law", json.dumps(policy["strategy_notes"]))

    def test_a_code_that_holds_parents_and_parents_in_law_gets_5(self):
        """One source code that holds both groups maps to 5. Owner,
        2026-10-03: "Geo code 5, parents-in-law should be others"."""
        found = self.requirements()
        statement = found["other_relatives"]["statement"]
        for words in ("A source code that holds both the head's own parents and "
                      "the parents of the spouse maps to 5 (other relatives), "
                      "because the data cannot separate them.",
                      "An example is GEO code 5, \"Parents of the head of the "
                      "household or the spouse\".",
                      "A code that holds only the head's own parents still maps "
                      "to 4.",
                      "Owner, 2026-10-03: \"Geo code 5, parents-in-law should "
                      "be others\"."):
            self.assertIn(words, statement)
        self.assertEqual("User decision", found["other_relatives"]["source_heading"])
        # The other direction: a code with only the head's own parents keeps 4.
        self.assertIn("the head's own parents to 4",
                      found["relationship_groups"]["statement"])
        self.assertNotIn("maps to 4", statement.replace(
            "A code that holds only the head's own parents still maps to 4.", ""))

    def test_the_head_rule_replaces_the_rule_of_two_heads(self):
        found = self.requirements()
        # CHANGED (2026-10-27, the card agent): and best_source, the
        # requirement that every contract gets.
        self.assertEqual({"country_mapping", "relationship_groups", "other_relatives",
                          "one_head", "other_members", "best_source"}, set(found))
        statement = found["one_head"]["statement"]
        for words in ("do not repair the heads", "exactly one head",
                      "the rank-1 spouse becomes the head",
                      "the other heads get 5", "male first, then older, then the "
                      "lowest pid", "a missing sex or age ranks last"):
            self.assertIn(words, statement)
        self.assertNotIn("Preserve all reported heads", json.dumps(found))
        self.assertNotIn("absent-head",
                         json.dumps(self.contract()["x-gld"]["allowed_strategies"]))

    def test_the_var_page_states_the_same(self):
        page = VAR_PAGE.read_text(encoding="utf-8")
        for words in ("Code a parent-in-law (a parent of the spouse) and a foster "
                      "child as code 5 (other relatives).",
                      "code gives each household (`hhid`) exactly one head",
                      "the spouse (code 2) becomes the head",
                      "the other heads get code 5 (other relatives)",
                      "A person with a missing sex or age ranks after every person "
                      "with a known value.",
                      "A remaining tie takes the lowest `pid`",
                      "- A parent-in-law and a foster child have code 5."):
            self.assertIn(words, page)
        for words in ("A parent-in-law also maps to code 4",
                      "Retain the household's reported head assignments",
                      "Preserve households with two or more reported heads",
                      "linking spouse's household membership",
                      "Forcing every household to have exactly one head"):
            self.assertNotIn(words, page)


if __name__ == "__main__":
    unittest.main()
