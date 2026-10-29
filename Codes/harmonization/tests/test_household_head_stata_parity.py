"""The Python executor and the Stata block give the same head rule (build D).

Added (2026-10-02, build D head rule). Set GLD_STATA_EXE to a Stata console
executable. The owner, 2026-10-02: "So there should be one household head...
Its the spouse thats next as household head." For each case the Python
executor gives the relationharm rows, and the do-file asserts each row from
those rows after it runs the rendered block. The approved hhid, pid, male and
age are columns of the data for Stata and approved columns for Python, as in
the do-file, where their blocks come before the relationharm block.

The skill's Stata pattern (skills/gld_hh_head_recode/SKILL.md) sorts with
`gsort hhid -head_priority -male -age`. The brief of the build said that this
puts a missing sex or age first, because Stata sorts a missing value as the
largest number. Measured on Stata 19.0 MP (2026-10-02), gsort puts a missing
value last in a descending sort too, and only its option mfirst puts it
first. One test records both orders. The rendered block uses no gsort: it
sorts on an explicit sex rank and on the negative age, so a missing value
ranks last with no option, and the same data gives the Python rows. Every
household, person, code and value in here is invented.

CHANGED (2026-10-03, rank fix): the block sorts on a completeness flag
first, so a person with a known sex and a known age ranks before every person
with a missing sex or a missing age. Question: "Does a man with no age rank
before a woman with an age?" Owner, 2026-10-03: "Yes, women with age is
prioritized". The skill's gsort sorts on the sex first, so it gives the head
to the man with no age. One test records that order.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_executor as executor  # noqa: E402
from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: E402
from test_household_head import (  # noqa: E402
    EXPECTED, people_columns, relationharm_recode,
)
from test_run_stata_parity import run_stata  # noqa: E402
from test_template_adapter import both_forms, form_texts, render  # noqa: E402

NAN = float("nan")
PASSED = "HEAD_PARITY_PASSED"
TEXT_KEYS = {"rel": "numeric", "hhid": "string", "pid": "string",
             "male": "numeric", "age": "numeric"}


def scoped_recode() -> dict:
    """The recode with a scope: a member with inhh == 1 is in the scope."""
    proposal = relationharm_recode()
    proposal["sources"].append({"id": "inhh", "kind": "raw_answer",
                                "missing_codes": []})
    proposal["scope"]["applies_if"] = {"input": {"source_id": "inhh"},
                                       "operator": "eq", "value": 1}
    return proposal


def numbered_case() -> tuple[dict, dict, dict]:
    """Number keys: hhid 1 to 3, and a tie that pid decides as a number (9
    before 10). Household 3 has no head and two spouses of one sex."""
    source = {"rel": [1.0, 1.0, 3.0, 3.0, 3.0, 2.0, 2.0]}
    approved = {"hhid": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0, 3.0],
                "pid": [10.0, 9.0, 11.0, 20.0, 21.0, 30.0, 31.0],
                "male": [1.0, 1.0, 0.0, 0.0, NAN, 0.0, 0.0],
                "age": [45.0, 45.0, 12.0, 30.0, 90.0, NAN, 41.0]}
    types = {name: "numeric" for name in (*source, *approved)}
    return source, approved, types


def scoped_case() -> tuple[dict, dict, dict]:
    """A scope that leaves out the eldest man of household s: he is no
    candidate, so the man of 30 becomes the head."""
    source = {"rel": [3.0, 3.0, 3.0, 1.0, 2.0], "inhh": [2.0, 1.0, 1.0, 1.0, 1.0]}
    approved = {"hhid": ["s", "s", "s", "t", "t"], "pid": ["s1", "s2", "s3", "t1", "t2"],
                "male": [1.0, 1.0, 0.0, 1.0, 0.0], "age": [80.0, 30.0, 40.0, 50.0, 48.0]}
    types = {"rel": "numeric", "inhh": "numeric", "hhid": "string", "pid": "string",
             "male": "numeric", "age": "numeric"}
    return source, approved, types


def case_text(name, proposal, source, approved, types, *, wrong=False):
    """The do-file lines of one case and the Python rows. ``wrong`` asserts
    the source codes with no head rule, so Stata must refuse them."""
    execution = executor.execute_variable(
        proposal, source, column_types={k: types[k] for k in source},
        approved_columns=approved)
    values = execution.result.after["relationharm"]
    shown = [None if value != value else value for value in source["rel"]] \
        if wrong else values
    block = render(proposal, column_types={k: types[k] for k in source},
                   available_columns=set(source))
    lines = [f"* case: {name}", *setup_lines({**source, **approved}, types),
             block.rstrip("\n"), *assertion_lines("relationharm", shown)]
    return lines, values


def all_cases(*, wrong=False):
    text = ["clear all", "set more off"]
    rows = {}
    source, approved = people_columns(numbers=True)
    cases = [("the invented households", relationharm_recode(), source, approved,
              TEXT_KEYS),
             ("number keys", relationharm_recode(), *numbered_case()),
             ("a scope", scoped_recode(), *scoped_case())]
    for name, proposal, source, approved, types in cases:
        lines, values = case_text(name, proposal, source, approved, types,
                                  wrong=wrong and name == "the invented households")
        text += lines
        rows[name] = values
    return text, rows


# Added (2026-10-03, build D test gaps): the cases of the spouse step and of
# the pid that no Stata test held. Text keys. p: no head, two spouses and an
# older man who is no spouse (the male spouse). q: no head, three female
# spouses and an older man (the oldest spouse). r: two male heads of one age,
# the lowest pid in the first row (r1 stays). u and v: two male heads of one
# age, one with no pid (the man with a pid stays). w: no head, no spouse, two
# men of one age, the first with no pid (the second man).
GAP_TEXT = (
    {"rel": [2.0, 2.0, 3.0, 2.0, 2.0, 2.0, 5.0, 1.0, 1.0, 3.0, 1.0, 1.0, 1.0,
             1.0, 3.0, 3.0]},
    {"hhid": ["p"] * 3 + ["q"] * 4 + ["r"] * 3 + ["u"] * 2 + ["v"] * 2 + ["w"] * 2,
     "pid": ["p1", "p2", "p3", "q1", "q2", "q3", "q4", "r1", "r2", "r3", "", "u2",
             "v2", "", "", "w2"],
     "male": [0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0,
              1.0, 1.0, 1.0],
     "age": [50.0, 30.0, 70.0, 30.0, 45.0, 40.0, 80.0, 45.0, 45.0, 12.0, 45.0,
             45.0, 45.0, 45.0, 40.0, 40.0]},
    TEXT_KEYS)
GAP_TEXT_ROWS = [2, 1, 3, 2, 1, 2, 5, 1, 5, 3, 5, 1, 1, 5, 3, 1]
# Number keys. 1: no head, two spouses and an older man who is no spouse (the
# male spouse). 2: two male heads of one age, the first with no pid (pid 5
# stays). 3: two female heads of one age, the lowest pid in the first row.
GAP_NUMBERS = (
    {"rel": [2.0, 2.0, 3.0, 1.0, 1.0, 1.0, 1.0]},
    {"hhid": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0, 3.0],
     "pid": [1.0, 2.0, 3.0, NAN, 5.0, 6.0, 7.0],
     "male": [1.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0],
     "age": [35.0, 40.0, 75.0, 45.0, 45.0, 50.0, 50.0]},
    {name: "numeric" for name in ("rel", "hhid", "pid", "male", "age")})
GAP_NUMBER_ROWS = [1, 2, 3, 5, 1, 1, 5]


# Added (2026-10-03, rank fix): the cases of the owner's answer on the rank.
# Owner, 2026-10-03: "Yes, women with age is prioritized". Text keys. x: no
# head, no spouse, a man with no age and a woman of 40 (the woman). y: two
# heads, a man with no age and a woman of 35 (the woman stays). s: no head,
# two spouses (a man with no age and a woman of 35) and an older man who is
# no spouse (the woman). k: no head, no spouse, a man with no age, a woman of
# 50 and a man of 30 (the man of 30). n: no head, no spouse, a person with no
# sex (80), a man with no age and a woman of 40 (the woman). o: no head, no
# spouse, a person with no sex (80) and a man with no age (the man). t: no
# head, no spouse, two women of 40 and a man with no age (a tie: t1). v:
# three heads, two men with no age and a woman of 40 (the woman stays).
RANK_TEXT = (
    {"rel": [3.0, 3.0, 1.0, 1.0, 2.0, 2.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0,
             3.0, 3.0, 3.0, 3.0, 3.0, 1.0, 1.0, 1.0]},
    {"hhid": ["x"] * 2 + ["y"] * 2 + ["s"] * 3 + ["k"] * 3 + ["n"] * 3
             + ["o"] * 2 + ["t"] * 3 + ["v"] * 3,
     "pid": ["x1", "x2", "y1", "y2", "s1", "s2", "s3", "k1", "k2", "k3", "n1",
             "n2", "n3", "o1", "o2", "t2", "t1", "t3", "v1", "v2", "v3"],
     "male": [1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0, NAN, 1.0, 0.0,
              NAN, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0],
     "age": [NAN, 40.0, NAN, 35.0, NAN, 35.0, 70.0, NAN, 50.0, 30.0, 80.0, NAN,
             40.0, 80.0, NAN, 40.0, 40.0, NAN, NAN, NAN, 40.0]},
    TEXT_KEYS)
RANK_TEXT_ROWS = [3, 1, 5, 1, 2, 1, 3, 3, 3, 1, 3, 3, 1, 3, 1, 3, 1, 3, 5, 5, 1]
# The rows of the old rank, which ranked the sex first and the age second.
RANK_TEXT_OLD_ROWS = [1, 3, 1, 5, 1, 2, 3, 3, 3, 1, 3, 1, 3, 3, 1, 3, 3, 1, 1,
                      5, 5]
# Number keys. 1: no head, no spouse, two women of 40 and a man with no age
# (a tie: pid 9). 2: two heads, a person with no sex (70) and a woman of 30
# (the woman stays). 3: two heads, a man with no age and a woman of 60 (the
# woman stays). 4: no head, no spouse, a man with no age and a person with no
# sex (50) (the man).
RANK_NUMBERS = (
    {"rel": [3.0, 3.0, 3.0, 1.0, 1.0, 1.0, 1.0, 3.0, 3.0]},
    {"hhid": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0, 3.0, 4.0, 4.0],
     "pid": [10.0, 9.0, 8.0, 1.0, 2.0, 5.0, 6.0, 7.0, 4.0],
     "male": [0.0, 0.0, 1.0, NAN, 0.0, 1.0, 0.0, 1.0, NAN],
     "age": [40.0, 40.0, NAN, 70.0, 30.0, NAN, 60.0, NAN, 50.0]},
    {name: "numeric" for name in ("rel", "hhid", "pid", "male", "age")})
RANK_NUMBER_ROWS = [3, 1, 3, 5, 1, 5, 1, 1, 3]
RANK_NUMBER_OLD_ROWS = [3, 3, 1, 5, 1, 1, 5, 1, 3]


# The skill's pattern, as SKILL.md prints it, after relationharm holds the
# source codes. Only `sort hhid pid` at the end restores the order.
SKILL_PATTERN = [
    "gen byte reported_head = relationharm == 1 if !missing(relationharm)",
    "bys hhid: egen byte nheads = total(reported_head)",
    "gen byte head_priority = reported_head",
    "gsort hhid -head_priority -male -age",
    "by hhid: gen long hh_rank = _n",
    "replace relationharm = 1 if nheads == 0 & hh_rank == 1",
    "replace relationharm = 5 if nheads > 1 & reported_head == 1",
    "replace relationharm = 1 if nheads > 1 & hh_rank == 1",
    "sort hhid pid",
    "drop reported_head nheads head_priority hh_rank",
]
# g: no head, no spouse; g1 has no sex (80), g2 is a man with no age, g3 is
# a man of 30. m: two male heads; m1 has no age, m2 is 20.
MISSING_DATA = {"rel": [3.0, 3.0, 3.0, 1.0, 1.0],
                "hhid": ["g", "g", "g", "m", "m"],
                "pid": ["g1", "g2", "g3", "m1", "m2"],
                "male": [NAN, 1.0, 1.0, 1.0, 1.0],
                "age": [80.0, NAN, 30.0, NAN, 20.0]}


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class HeadStataParityTests(unittest.TestCase):
    # CHANGED (2026-10-28, readable code): the cases run the plain form of
    # the blocks and then the compiled form (_plain_lines patched to None)
    # when the two texts differ. The head rule has two forms since the
    # second step of the plain form, so both forms run.

    def test_python_and_stata_give_the_same_heads(self):
        _text, rows = all_cases()
        self.assertEqual(EXPECTED, rows["the invented households"])
        self.assertEqual([5, 1, 3, 1, 3, 2, 1], rows["number keys"])
        self.assertEqual([None, 1, 3.0, 1.0, 2.0], rows["a scope"])
        text = both_forms(lambda: all_cases()[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_stata_refuses_the_rows_without_the_head_rule(self):
        for form, text in form_texts(lambda: all_cases(wrong=True)[0]):
            with self.subTest(form=form):
                text.append(f'display "{PASSED}"')
                output = run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)

    def test_two_spouses_and_the_pid_ties_give_the_same_heads(self):
        # Added (2026-10-03, build D test gaps): Python gives the hand-written
        # rows, and Stata gives the Python rows. Owner, 2026-10-02: "Its the
        # spouse thats next as household head."
        text = ["clear all", "set more off"]
        for name, (source, approved, types), expected in (
                ("gaps, text keys", GAP_TEXT, GAP_TEXT_ROWS),
                ("gaps, number keys", GAP_NUMBERS, GAP_NUMBER_ROWS)):
            lines, values = case_text(name, relationharm_recode(), source,
                                      approved, types)
            with self.subTest(case=name):
                self.assertEqual(expected, values)
            text += lines
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        # The other direction: Stata refuses the rows that rank every member
        # when a household has two or more spouses. The older man who is no
        # spouse is the head in p and q.
        source, approved, types = GAP_TEXT
        wrong_rows = list(GAP_TEXT_ROWS)
        wrong_rows[0:7] = [2, 2, 1, 2, 2, 2, 1]
        block = render(relationharm_recode(), column_types={"rel": "numeric"},
                       available_columns={"rel"})
        wrong = ["clear all", "set more off", *setup_lines({**source, **approved}, types),
                 block.rstrip("\n"), *assertion_lines("relationharm", wrong_rows),
                 f'display "{PASSED}"']
        output = run_stata("\n".join(wrong) + "\n")
        self.assertNotIn(f"\n{PASSED}\n", output)
        self.assertIn("assertion is false", output)

    def test_a_missing_sex_or_age_ranks_last_in_the_block_and_in_gsort(self):
        types = {"rel": "numeric", "hhid": "string", "pid": "string",
                 "male": "numeric", "age": "numeric"}
        source = {"rel": MISSING_DATA["rel"]}
        approved = {name: MISSING_DATA[name] for name in ("hhid", "pid", "male", "age")}
        values = executor.execute_variable(
            relationharm_recode(), source, column_types={"rel": "numeric"},
            approved_columns=approved).result.after["relationharm"]
        # Python: the man of 30 and the man of 20 are the heads.
        self.assertEqual([3.0, 3.0, 1, 5.0, 1], values)
        # The skill's pattern as printed: gsort puts the missing values last,
        # so it gives the same heads. With mfirst it gives the head to the
        # person with no sex and keeps the man with no age.
        for option, heads, others in (
                ("", ("g3", "m2"), ("g1", "m1")),
                (", mfirst", ("g1", "m1"), ("g3", "m2"))):
            with self.subTest(option=option or "default"):
                pattern = [line + option if line.startswith("gsort") else line
                           for line in SKILL_PATTERN]
                skill = ["clear all", "set more off", *setup_lines(MISSING_DATA, types),
                         "gen double relationharm = rel", *pattern,
                         *(f'assert relationharm == 1 if pid == "{pid}"' for pid in heads),
                         f'assert relationharm == 3 if pid == "{others[0]}"',
                         f'assert relationharm == 5 if pid == "{others[1]}"',
                         f'display "{PASSED}"']
                output = run_stata("\n".join(skill) + "\n")
                self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        block = render(relationharm_recode(), column_types={"rel": "numeric"},
                       available_columns={"rel"})
        self.assertNotIn("gsort", block)
        fixed = ["clear all", "set more off", *setup_lines(MISSING_DATA, types),
                 block.rstrip("\n"), *assertion_lines("relationharm", values),
                 f'display "{PASSED}"']
        output = run_stata("\n".join(fixed) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])


    def test_a_woman_with_an_age_ranks_before_a_man_with_no_age(self):
        # Added (2026-10-03, rank fix): Python gives the hand-written rows,
        # and Stata gives the Python rows. Owner, 2026-10-03: "Yes, women
        # with age is prioritized".
        cases = (("rank, text keys", RANK_TEXT, RANK_TEXT_ROWS, RANK_TEXT_OLD_ROWS),
                 ("rank, number keys", RANK_NUMBERS, RANK_NUMBER_ROWS,
                  RANK_NUMBER_OLD_ROWS))
        text = ["clear all", "set more off"]
        for name, (source, approved, types), expected, _old in cases:
            lines, values = case_text(name, relationharm_recode(), source,
                                      approved, types)
            with self.subTest(case=name):
                self.assertEqual(expected, values)
            text += lines
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        # The other direction: Stata refuses the rows of the old rank, which
        # ranked the sex first and the age second, in each case.
        block = render(relationharm_recode(), column_types={"rel": "numeric"},
                       available_columns={"rel"})
        for name, (source, approved, types), _expected, old in cases:
            with self.subTest(case=name, rows="old rank"):
                wrong = ["clear all", "set more off",
                         *setup_lines({**source, **approved}, types),
                         block.rstrip("\n"), *assertion_lines("relationharm", old),
                         f'display "{PASSED}"']
                output = run_stata("\n".join(wrong) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)
        # The skill's pattern as printed sorts on the sex first, so it gives
        # the head to the man with no age (x1). The block does not follow it.
        source, approved, types = RANK_TEXT
        data = {name: values[:2] for name, values in {**source, **approved}.items()}
        skill = ["clear all", "set more off", *setup_lines(data, types),
                 "gen double relationharm = rel", *SKILL_PATTERN,
                 'assert relationharm == 1 if pid == "x1"',
                 'assert relationharm == 3 if pid == "x2"', f'display "{PASSED}"']
        output = run_stata("\n".join(skill) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])


if __name__ == "__main__":
    unittest.main()
