"""The before and after columns of the relationharm card, and the household
list household-heads.csv (2026-10-03).

Owner, 2026-10-03, on the head rule table: "I thinks its better to present
it like that before the code and after the code, the household id should he
stored somewhere but not in the output bec its too long but if i pull it up
i should be able to see the hhid."

The NUMBERS table of the relationharm card has a "before" column (the codes
after the agent's recode, before the head rule) and an "after" column (after
the head rule), with the share after. The executor writes the rows of the
people that the rule changed or flagged to household-heads.csv in the attempt
folder, in the run that writes result.json. The card shows one line with the
name of the file and its row count, never an id. The file is the one place
where the run keeps an hhid and a pid; no payload, prompt, request log or
screen line holds a value of it.

Added (2026-10-03, household list, fixer): five more groups of tests.
An integer id of 16 and of 18 digits keeps its digits, from an integer column
and from a text column. result.json keeps the SHA-256 of the file, and the
card gives a fail line when the file changed. A card whose "Other values"
row exists only before the rule. The exact check of the summary before the
rule when the rows are in hand. The file tool and the document facts of the
harmonization agents refuse household-heads.csv. The other tool families are
tested in Codes/readiness/tests/test_household_guard.py.

Every household, person, id and value in here is invented. The expected rows
and lines are written by hand. No model call and no network call happen.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import random
import shutil
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import document_access  # noqa: E402
import household_guard  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import section_session  # noqa: E402
import test_file_reads as reads  # noqa: E402
import test_household_head as head_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_variable_card as card_tests  # noqa: E402

RULE = checker_layer.household_head
HEADER = "hhid,pid,before,after,reason\n"
REPO = HERE.parents[2]

# The rows of head_tests.PEOPLE, by hand. a: one head, no row. b, c, d, g
# and j: the new head. e and f: every reported head, the kept head 1 to 1
# and the other heads 1 to 5. h: two heads of the same sex and age, the
# lowest pid h1 stays and gets the tie. i: every member, with no code.
# z1 has no hhid and gets no row.
PEOPLE_ROWS = [
    ("b", "b1", "2", "1", "no head"),
    ("c", "c3", "2", "1", "no head"),
    ("d", "d3", "6", "1", "no head"),
    ("e", "eA", "1", "5", "two or more heads"),
    ("e", "eB", "1", "1", "two or more heads"),
    ("f", "f1", "1", "5", "two or more heads"),
    ("f", "f2", "1", "1", "two or more heads"),
    ("f", "f3", "1", "5", "two or more heads"),
    ("g", "g3", "3", "1", "no head"),
    ("h", "h2", "1", "5", "two or more heads"),
    ("h", "h1", "1", "1", "two or more heads; tie, lowest pid"),
    ("i", "i1", "", "", "no relationharm value"),
    ("i", "i2", "", "", "no relationharm value"),
    ("j", "j1", "", "1", "no head"),
]

# The invented ids of the boundary tests. No other text of the run holds them.
HHID_SENTINEL = ("HHID_SENTINEL_40917_A", "HHID_SENTINEL_40917_A",
                 "HHID_SENTINEL_40917_B", "HHID_SENTINEL_40917_B",
                 "HHID_SENTINEL_40917_C")
PID_SENTINEL = ("PID_SENTINEL_60283_1", "PID_SENTINEL_60283_2",
                "PID_SENTINEL_60283_3", "PID_SENTINEL_60283_4",
                "PID_SENTINEL_60283_5")


def listed(rel, hhid, pid, male, age, in_scope=None):
    """The values, the counts and the list rows of the rule."""
    rows: list = []
    columns = {"hhid": hhid, "pid": pid, "male": male, "age": age}
    scope = [True] * len(rel) if in_scope is None else in_scope
    values, counts = RULE(rel, columns, scope, listing=rows)
    return values, counts, rows


def list_counts(counts):
    """The head counts that the list rows give: every count but households."""
    return {name: counts[name] for name in checker_layer.HOUSEHOLD_LIST_COUNTS}


class TheListRowTests(unittest.TestCase):
    """checker_layer.household_head gives one row for each person that it
    changed or flagged, and household_list_counts gives the counts back."""

    def test_each_reason_gives_its_rows(self):
        source, columns = head_tests.people_columns()
        rows: list = []
        values, counts = RULE(source["rel"], columns, [True] * len(source["rel"]),
                              listing=rows)
        self.assertEqual(PEOPLE_ROWS, rows)
        self.assertEqual(head_tests.EXPECTED, values)
        self.assertEqual(list_counts(head_tests.EXPECTED_COUNTS),
                         checker_layer.household_list_counts(rows))
        # The other direction: without a list, the rule gives the same
        # values and counts.
        self.assertEqual((head_tests.EXPECTED, head_tests.EXPECTED_COUNTS),
                         RULE(source["rel"], columns, [True] * len(source["rel"])))

    def test_a_tie_in_a_household_with_no_head_marks_the_new_head(self):
        # Two male spouses of 40: the lowest pid t1 becomes head, and the
        # other spouse keeps 2 and gets no row.
        _values, counts, rows = listed([2, 2, 3], ["t", "t", "t"], ["t2", "t1", "t3"],
                                       [1, 1, 0], [40, 40, 12])
        self.assertEqual([("t", "t1", "2", "1", "no head; tie, lowest pid")], rows)
        self.assertEqual(1, counts["tied_households"])
        # No tie: the older spouse becomes head with the plain reason.
        _values, counts, rows = listed([2, 2, 3], ["t", "t", "t"], ["t2", "t1", "t3"],
                                       [1, 1, 0], [41, 40, 12])
        self.assertEqual([("t", "t2", "2", "1", "no head")], rows)
        self.assertEqual(0, counts["tied_households"])

    def test_no_change_and_no_flag_give_no_row(self):
        values, counts, rows = listed([1, 2, 3, 1, 3], ["a", "a", "a", "b", "b"],
                                      ["1", "2", "3", "1", "2"], [1, 0, 1, 0, 1],
                                      [50, 48, 20, 70, 40])
        self.assertEqual([], rows)
        self.assertEqual([1, 2, 3, 1, 3], values)
        self.assertEqual(dict.fromkeys(checker_layer.HOUSEHOLD_LIST_COUNTS, 0),
                         checker_layer.household_list_counts(rows))
        # A member outside the scope and a row with no hhid never get a row.
        _values, _counts, rows = listed([None, 3], ["a", ""], ["1", "2"], [1, 1],
                                        [30, 30], in_scope=[False, True])
        self.assertEqual([], rows)

    def test_the_text_of_ids_and_codes(self):
        # A whole number has no ".0", a fraction and a number above 2**53
        # keep the float form, a text keeps its leading zeros, and a float
        # code is a whole code.
        _values, _counts, rows = listed(
            [2.0, 3.0, 3.0, 3.0], [101.0, 101.0, "007", "007"],
            [2.0, 1.5, 9007199254740993.0, "01"], [1, 0, 1, 0], [40, 30, 40, 30])
        self.assertEqual([("101", "2", "2", "1", "no head"),
                          ("007", "9007199254740992.0", "3", "1", "no head")], rows)
        self.assertEqual("1.5", checker_layer.list_text(1.5))
        self.assertEqual("", checker_layer.list_text(float("nan")))
        self.assertEqual("", checker_layer.list_text(""))
        self.assertEqual(" ", checker_layer.list_text(" "))

    def test_long_integer_ids_keep_their_digits(self):
        # Added (fixer): an integer id above 2**53 keeps its digits, with no
        # float step: a 16-digit and an 18-digit id, from an integer column
        # (Python int and numpy int64) and from a text column. Before, the
        # 16-digit id came out as 9300000000000000.0.
        import numpy  # noqa: PLC0415

        sixteen, eighteen = 9300000000000001, 123456789012345679
        self.assertGreater(sixteen, 2 ** 53)
        self.assertNotEqual(sixteen, int(float(sixteen)))
        expected = [("9300000000000001", "123456789012345671", "2", "1", "no head"),
                    ("123456789012345679", "9300000000000003", "3", "1", "no head")]
        columns = {
            "an integer column": ([sixteen, sixteen, eighteen, eighteen],
                                  [123456789012345671, 123456789012345673,
                                   9300000000000003, 9300000000000005]),
            "a numpy integer column": (
                list(numpy.array([sixteen, sixteen, eighteen, eighteen],
                                 dtype=numpy.int64)),
                list(numpy.array([123456789012345671, 123456789012345673,
                                  9300000000000003, 9300000000000005],
                                 dtype=numpy.int64))),
            "a text column": (["9300000000000001", "9300000000000001",
                               "123456789012345679", "123456789012345679"],
                              ["123456789012345671", "123456789012345673",
                               "9300000000000003", "9300000000000005"]),
        }
        for label, (hhid, pid) in columns.items():
            with self.subTest(column=label):
                _values, _counts, rows = listed([2, 3, 3, 4], hhid, pid,
                                                [1, 0, 1, 0], [40, 30, 50, 20])
                self.assertEqual(expected, rows)
        # A float column keeps the float form, because the column itself
        # holds a float (unchanged).
        self.assertEqual("9007199254740992.0",
                         checker_layer.list_text(9007199254740993.0))

    def test_the_counts_of_the_rows_refuse_a_row_that_does_not_fit(self):
        bad = [
            ("x", "1", "1", "1", "no head"),            # a head cannot be new
            ("x", "1", "2", "5", "no head"),            # a new head ends at 1
            ("x", "1", "3", "5", "two or more heads"),  # only a head moves to 5
            ("x", "1", "1", "3", "two or more heads"),  # a head ends at 1 or 5
            ("x", "1", "1", "5", "two or more heads; tie, lowest pid"),
            ("x", "1", "", "", "no relationharm value; tie, lowest pid"),
            ("x", "1", "2", "1", "no head; tie"),
            ("x", "1", "3", "", "no relationharm value"),
            ("x", "1", "2", "1", "no spouse"),
            ("x", "1", "2", "1"),
            ("x", "1", 2, "1", "no head"),
        ]
        for row in bad:
            with self.subTest(row=row):
                with self.assertRaises(ValueError):
                    checker_layer.household_list_counts([row])
        # The other direction: each good form counts. Two rows of one
        # household with no value count one household.
        good = [("x", "1", "2", "1", "no head; tie, lowest pid"),
                ("y", "1", "1", "1", "two or more heads"),
                ("y", "2", "1", "5", "two or more heads"),
                ("z", "1", "", "", "no relationharm value"),
                ("z", "2", "", "", "no relationharm value")]
        self.assertEqual({"no_head_households": 1, "multiple_head_households": 1,
                          "new_heads": 1, "heads_to_other": 1, "tied_households": 1,
                          "no_relationship_households": 1},
                         checker_layer.household_list_counts(good))

    def test_the_rows_give_the_counts_of_the_rule_on_random_households(self):
        # 300 random invented datasets. Each row's codes equal the codes of
        # its person before and after the rule, and the rows give the head
        # counts of the rule.
        draw = random.Random(20261003)
        for case in range(300):
            rel, hhid, pid, male, age = [], [], [], [], []
            for house in range(draw.randint(1, 12)):
                for person in range(draw.randint(1, 5)):
                    rel.append(draw.choice([1, 1, 2, 3, 4, 5, 6, None]))
                    hhid.append(f"h{house}")
                    pid.append(f"p{house}-{person}")
                    male.append(draw.choice([0, 1, None]))
                    age.append(draw.choice([20, 30, 40, None]))
            values, counts, rows = listed(rel, hhid, pid, male, age)
            with self.subTest(case=case):
                self.assertEqual(list_counts(counts),
                                 checker_layer.household_list_counts(rows))
                where = {ident: index for index, ident in enumerate(pid)}
                for _house, ident, before, after, _reason in rows:
                    self.assertEqual(checker_layer.list_text(rel[where[ident]]), before)
                    self.assertEqual(checker_layer.list_text(values[where[ident]]), after)
                changed = {pid[index] for index in range(len(rel))
                           if values[index] != rel[index]}
                self.assertLessEqual(changed, {row[1] for row in rows})


class HeadAttempt(unittest.TestCase):
    """The attempt fixture of the card tests: five invented people in three
    households, a relationharm recode of Region, and the real executor, the
    real runtime and the real persistence step."""

    def setUp(self):
        self.case = card_tests.VariableCardTests(
            "test_approve_saves_the_complete_result_scope")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def attempt(self, region, *, male=(1, 0, 1, 0, 1), age=(40, 38, 30, 28, 50),
                hhid=(1, 1, 2, 2, 3), pid=(1, 2, 1, 2, 1), name="h-1"):
        before = {**card_tests.columns(), "Region": list(region)}
        approved = {"hhid": list(hhid), "pid": list(pid),
                    "male": list(male), "age": list(age)}
        return self.case.attempt(self.case.relationharm_recode(), name=name,
                                 before=before, approved=approved,
                                 keys=(hhid, pid))

    def root_of(self, name):
        return (self.case.harmonization / "variables" / "relationharm"
                / "attempts" / name)

    @staticmethod
    def file_text(root):
        return (root / review.HOUSEHOLD_LIST).read_text(encoding="utf-8")

    @staticmethod
    def saved(root):
        return json.loads((root / review.RESULT_RECORD).read_text())

    def numbers(self, root):
        """The NUMBERS lines of the card, without the label column."""
        lines = self.case.card(root)
        start = next(i for i, line in enumerate(lines) if line.startswith("NUMBERS"))
        end = next(i for i in range(start + 1, len(lines))
                   if lines[i].startswith("-") or lines[i][:1].isalpha())
        return [line[11:] for line in lines[start:end]]

    # A: household 1 has two heads of the same sex and age (a tie), household
    # 2 has no head and no spouse, household 3 has no relationharm value.
    TIES = dict(region=(1.0, 1.0, 3.0, 3.0, 99.0), male=(1, 1, 1, 0, 1),
                age=(40, 40, 30, 28, 50))
    # B: household 1 has no head and two male spouses of 40 (a tie).
    SPOUSES = dict(region=(2.0, 2.0, 1.0, 3.0, 1.0), male=(1, 1, 0, 1, 1),
                   age=(40, 40, 50, 30, 60))
    # C: every household has one head, so the rule changes nothing.
    NO_CHANGE = dict(region=(1.0, 2.0, 1.0, 3.0, 1.0))


class TheFileTests(HeadAttempt):
    """household-heads.csv in the attempt folder."""

    def test_the_file_has_a_row_for_each_reason(self):
        root = self.attempt(**self.TIES)
        self.assertEqual(HEADER
                         + '1,1,1,1,"two or more heads; tie, lowest pid"\n'
                         + "1,2,1,5,two or more heads\n"
                         + "2,1,3,1,no head\n"
                         + "3,1,,,no relationharm value\n", self.file_text(root))
        root = self.attempt(**self.SPOUSES, name="h-2")
        self.assertEqual(HEADER + '1,1,2,1,"no head; tie, lowest pid"\n',
                         self.file_text(root))
        # The file sits next to result.json, and result.json holds no row.
        self.assertTrue((root / review.RESULT_RECORD).is_file())
        self.assertNotIn("no head", (root / review.RESULT_RECORD).read_text())

    def test_no_change_writes_the_header_only(self):
        # Decision: with no change and no flag, the file holds the header
        # only. A missing file then always means a fault or a result of
        # before 2026-10-03.
        root = self.attempt(**self.NO_CHANGE)
        self.assertEqual(HEADER, self.file_text(root))
        self.assertEqual([], review.read_household_list(root / review.HOUSEHOLD_LIST))
        self.assertIn("people listed in household-heads.csv             0",
                      self.numbers(root))

    def test_the_counts_of_the_file_equal_result_json(self):
        for name, case in (("a", self.TIES), ("b", self.SPOUSES),
                           ("c", self.NO_CHANGE)):
            with self.subTest(case=name):
                root = self.attempt(**case, name=name)
                rows = review.read_household_list(root / review.HOUSEHOLD_LIST)
                held = self.saved(root)["diagnostics"]["household_head"]
                self.assertEqual(list_counts(held),
                                 checker_layer.household_list_counts(rows))
        # The counts of the three cases are not all 0, so the comparison can
        # fail.
        held = self.saved(self.root_of("a"))["diagnostics"]["household_head"]
        self.assertEqual((1, 1, 1, 1, 1), (held["no_head_households"],
                                           held["multiple_head_households"],
                                           held["heads_to_other"],
                                           held["tied_households"],
                                           held["no_relationship_households"]))

    def test_the_save_refuses_a_list_or_a_summary_that_does_not_fit(self):
        real = review.persist_checked_attempt

        def changed(change):
            def persist(root, checked, *, execution_display=None, **others):
                display = copy.deepcopy(dict(execution_display))
                change(display)
                return real(root, checked, execution_display=display, **others)
            return persist

        def drop_row(display):
            display["household_list"] = display["household_list"][:-1]

        def other_code(display):
            first = list(display["household_list"][0])
            first[3] = "5"
            display["household_list"] = (tuple(first),
                                         *display["household_list"][1:])

        def more_heads_before(display):
            rows = display["household_head_before"]["distribution"]
            rows[0]["rows"] += 1
            rows[2]["rows"] -= 1

        cases = {
            "a row less": (drop_row, "household list does not match"),
            "another code": (other_code, "household list does not match"),
            "no list": (lambda d: d.pop("household_list"),
                        "household list does not match"),
            "no summary before": (lambda d: d.pop("household_head_before"),
                                  "valid summary before the head rule"),
            "other counts before": (more_heads_before,
                                    "valid summary before the head rule"),
        }
        for number, (label, (change, words)) in enumerate(cases.items()):
            with self.subTest(case=label):
                name = f"bad-{number}"
                with mock.patch.object(review, "persist_checked_attempt",
                                       changed(change)):
                    with self.assertRaisesRegex(review.ProposalReviewError, words):
                        self.attempt(**self.TIES, name=name)
                for artifact in (review.RENDERED_BLOCK, review.HOUSEHOLD_LIST,
                                 review.RESULT_RECORD, review.CHECKER_RECORD):
                    self.assertFalse((self.root_of(name) / artifact).exists(),
                                     artifact)
        # The other direction: the same display with no change is saved.
        root = self.attempt(**self.TIES, name="good")
        self.assertTrue((root / review.HOUSEHOLD_LIST).is_file())

    def test_long_ids_keep_their_digits_in_the_file(self):
        # Added (fixer): the real executor and persistence step write a
        # 16-digit and an 18-digit invented id as the approved column holds
        # them, from an integer column and from a text column.
        expected = (HEADER
                    + '9300000000000001,1,1,1,"two or more heads; tie, lowest pid"\n'
                    + "9300000000000001,2,1,5,two or more heads\n"
                    + "123456789012345679,123456789012345671,3,1,no head\n"
                    + "5,1,,,no relationharm value\n")
        keys = {
            "int": ((9300000000000001, 9300000000000001, 123456789012345679,
                     123456789012345679, 5),
                    (1, 2, 123456789012345671, 123456789012345673, 1)),
            "text": (("9300000000000001", "9300000000000001",
                      "123456789012345679", "123456789012345679", "5"),
                     ("1", "2", "123456789012345671", "123456789012345673", "1")),
        }
        for name, (hhid, pid) in keys.items():
            with self.subTest(column=name):
                root = self.attempt(**self.TIES, hhid=hhid, pid=pid, name=name)
                self.assertEqual(expected, self.file_text(root))

    def test_result_json_keeps_the_hash_of_the_file(self):
        # Added (fixer): result.json points to household-heads.csv with its
        # SHA-256, as it points to rendered-block.do, and holds no row.
        root = self.attempt(**self.TIES)
        path = root / review.HOUSEHOLD_LIST
        held = self.saved(root)["household_heads"]
        self.assertEqual({"ref": "household-heads.csv",
                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest()},
                         held)
        good = self.saved(root)
        self.assertEqual(good, review._read_variable_result(root, good, "relationharm"))
        # A pointer of another form, or no pointer in a result with the
        # summary before the rule, is refused.
        cases = {
            "another file": {"ref": "result.json", "sha256": held["sha256"]},
            "no hash": {"ref": "household-heads.csv", "sha256": "abc"},
            "another key": {**held, "rows": 4},
            "not a pointer": "household-heads.csv",
            "no pointer": None,
        }
        for label, pointer in cases.items():
            with self.subTest(case=label):
                bad = copy.deepcopy(good)
                if pointer is None:
                    del bad["household_heads"]
                else:
                    bad["household_heads"] = pointer
                with self.assertRaises(review.ProposalReviewError):
                    review._read_variable_result(root, bad, "relationharm")

    def test_the_file_is_create_once(self):
        # A file of another run in the attempt folder is never replaced.
        root = self.root_of("h-9")
        root.mkdir(parents=True)
        (root / review.HOUSEHOLD_LIST).write_text(HEADER, encoding="utf-8")
        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "household-heads.csv already exists"):
            self.attempt(**self.TIES, name="h-9")
        self.assertEqual(HEADER, self.file_text(root))
        self.assertFalse((root / review.RESULT_RECORD).exists())
        # The other direction: a file with the same bytes is kept, and the
        # result is saved.
        root = self.root_of("h-10")
        root.mkdir(parents=True)
        (root / review.HOUSEHOLD_LIST).write_text(HEADER, encoding="utf-8")
        self.attempt(**self.NO_CHANGE, name="h-10")
        self.assertTrue((root / review.RESULT_RECORD).is_file())


class TheCardColumnTests(HeadAttempt):
    """The "before" and "after" columns of NUMBERS, and the file line."""

    HEAD_LINES = 8  # the 7 count lines and the file line

    def test_the_columns_on_a_card_with_changes(self):
        lines = self.numbers(self.attempt(**self.TIES))
        self.assertEqual("people listed in household-heads.csv             4",
                         lines[7])
        self.assertEqual([
            "universe       everyone",
            "people asked   5",
            "head rule                     before     after   share",
            "1 head                             2         2   40.0%",
            "2 spouse                           0         0    0.0%",
            "3 children                         2         1   20.0%",
            "4 parents                          0         0    0.0%",
            "5 other relatives                  0         1   20.0%",
            "6 non-relatives                    0         0    0.0%",
            "Blank                              1         1   20.0%",
        ], lines[self.HEAD_LINES:self.HEAD_LINES + 10])
        lines = self.numbers(self.attempt(**self.SPOUSES, name="h-2"))
        self.assertEqual("1 head                             2         3   60.0%",
                         lines[self.HEAD_LINES + 3])
        self.assertEqual("2 spouse                           2         1   20.0%",
                         lines[self.HEAD_LINES + 4])

    def test_the_columns_on_a_card_with_no_changes(self):
        lines = self.numbers(self.attempt(**self.NO_CHANGE))
        self.assertEqual([
            "head rule                     before     after   share",
            "1 head                             3         3   60.0%",
            "2 spouse                           1         1   20.0%",
            "3 children                         1         1   20.0%",
            "4 parents                          0         0    0.0%",
            "5 other relatives                  0         0    0.0%",
            "6 non-relatives                    0         0    0.0%",
            "Blank                              0         0    0.0%",
        ], lines[self.HEAD_LINES + 2:self.HEAD_LINES + 10])

    def test_a_result_of_before_the_list_keeps_one_count_column(self):
        # A result of the head rule saved before 2026-10-03 has head counts,
        # no summary before the rule and no file. It still reads, its table
        # has one count column and no header line, and it has no file line.
        root = self.attempt(**self.TIES)
        old = self.saved(root)
        del old["diagnostics"]["household_head_before"]
        self.assertEqual(old, review._read_variable_result(root, old, "relationharm"))
        (root / review.HOUSEHOLD_LIST).unlink()
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        proposal = json.loads((root / "proposal.json").read_text())
        lines = review._variable_number_lines(screen, proposal, old, root=root)
        self.assertEqual("heads recoded to 5 (other relatives)             1",
                         lines[4])
        self.assertEqual("universe       everyone", lines[7])
        self.assertEqual("1 head                             2   40.0%", lines[9])
        self.assertFalse(any("household-heads.csv" in line
                             or line.startswith("head rule") for line in lines))

    def test_the_summary_before_the_rule_is_checked(self):
        root = self.attempt(**self.TIES)
        good = self.saved(root)
        self.assertEqual(good, review._read_variable_result(root, good, "relationharm"))

        def broken(change):
            bad = copy.deepcopy(good)
            change(bad)
            return bad

        def rows(result, index, step, *, after=False):
            summary = (result["summary"] if after
                       else result["diagnostics"]["household_head_before"])
            summary["distribution"][index]["rows"] += step

        # Before the rule (TIES): 1 head 2, 3 children 2, Blank 1. After:
        # 1 head 2, 3 children 1, 5 other relatives 1, Blank 1. One new head
        # and one head to 5.
        cases = {
            "one head more before": lambda r: (rows(r, 0, 1), rows(r, 2, -1)),
            "a code gains": lambda r: (rows(r, 2, -2), rows(r, 6, 2)),
            "code 5 gains more than the heads to 5": lambda r: (
                rows(r, 4, 1, after=True), rows(r, 2, -1, after=True)),
            "another total": lambda r: (r["diagnostics"][
                "household_head_before"].update(total_rows=6), rows(r, 6, 1)),
            "another form": lambda r: r["diagnostics"].update(
                household_head_before={"form": "counts", "total_rows": 5,
                                       "distinct_values": 1, "missing_rows": 1}),
            "no head counts": lambda r: r["diagnostics"].pop("household_head"),
        }
        for label, change in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(review.ProposalReviewError):
                    review._read_variable_result(root, broken(change), "relationharm")

    def test_the_file_line_fails_when_the_file_is_missing_unreadable_or_other(self):
        root = self.attempt(**self.TIES)
        path = root / review.HOUSEHOLD_LIST
        text = path.read_text(encoding="utf-8")
        self.assertIn("people listed in household-heads.csv             4",
                      self.numbers(root))
        cases = {
            "household-heads.csv does not match the counts above":
                text.rsplit("\n", 2)[0] + "\n",
            "household-heads.csv cannot be read": "id,person\n",
        }
        for words, content in cases.items():
            with self.subTest(words=words):
                path.write_text(content, encoding="utf-8")
                found = [line for line in self.numbers(root) if words in line]
                self.assertEqual(1, len(found))
                self.assertTrue(found[0].lstrip().lower().startswith("fail"),
                                found[0])
        path.unlink()
        found = [line for line in self.numbers(root)
                 if "household-heads.csv is missing" in line]
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].lstrip().lower().startswith("fail"))


class TheFixerCardTests(HeadAttempt):
    """Added (fixer): the hash check of the card, the "Other values" row that
    exists only before the rule, and the exact check of the summary before
    the rule when the rows are in hand."""

    def test_a_changed_file_gives_a_fail_line(self):
        root = self.attempt(**self.TIES)
        path = root / review.HOUSEHOLD_LIST
        self.assertIn("people listed in household-heads.csv             4",
                      self.numbers(root))
        # The pid of the household with no value changes. The counts and
        # the codes still fit, so only the hash finds the change.
        text = path.read_text(encoding="utf-8")
        self.assertIn("\n3,1,,,no relationharm value\n", text)
        path.write_text(text.replace("\n3,1,,,", "\n3,9,,,"), encoding="utf-8")
        found = [line for line in self.numbers(root)
                 if review.HOUSEHOLD_LIST_CHANGED in line]
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].lstrip().lower().startswith("fail"), found[0])
        self.assertFalse(any("people listed in" in line for line in self.numbers(root)))
        # The other direction: the bytes of before give the line again.
        path.write_text(text, encoding="utf-8")
        lines = self.numbers(root)
        self.assertIn("people listed in household-heads.csv             4", lines)
        self.assertFalse(any(review.HOUSEHOLD_LIST_CHANGED in line for line in lines))

    def test_an_other_values_row_that_exists_only_before_the_rule(self):
        # Mutant K8 of the verifier. The recode keeps the unmapped code 99.
        # Household 1: 99 (a man of 60, pid 1) and 3 (a woman of 20), no head
        # and no spouse, so the man becomes head, from 99 to 1. Households 2
        # and 3 have one head each. Before: 1 head 2, 3 children 1, Other 1,
        # Blank 1. After: 1 head 3, 3 children 1, Other 0, Blank 1.
        proposal = self.case.relationharm_recode()
        proposal["construction"] = {"strategy": "direct_copy", "source_id": "Region",
                                    "conversion": "lossless_numeric",
                                    "evidence_refs": ["e1"],
                                    "explanation": "Copy the invented column."}
        before = {**card_tests.columns(), "Region": [99.0, 3.0, 1.0, 1.0, float("nan")]}
        approved = {"hhid": [1, 1, 2, 3, 3], "pid": [1, 2, 1, 1, 2],
                    "male": [1, 0, 1, 1, 0], "age": [60, 20, 40, 30, 30]}
        root = self.case.attempt(proposal, name="other", before=before,
                                 approved=approved,
                                 keys=([1, 1, 2, 3, 3], [1, 2, 1, 1, 2]))
        self.assertEqual(HEADER + "1,1,99,1,no head\n", self.file_text(root))
        lines = self.numbers(root)
        self.assertEqual("people listed in household-heads.csv             1",
                         lines[7])
        self.assertEqual([
            "universe       everyone",
            "people asked   5",
            "head rule                          before     after   share",
            "1 head                                  2         3   60.0%",
            "2 spouse                                0         0    0.0%",
            "3 children                              1         1   20.0%",
            "4 parents                               0         0    0.0%",
            "5 other relatives                       0         0    0.0%",
            "6 non-relatives                         0         0    0.0%",
            "Other values (not a GLD code)           1         0    0.0%",
            "Blank                                   1         1   20.0%",
        ], lines[8:19])
        self.assertFalse(any(line.lstrip().lower().startswith("fail")
                             for line in lines), lines)

    def test_the_summary_before_the_rule_is_exact_with_the_rows(self):
        root = self.attempt(**self.TIES)
        good = self.saved(root)
        proposal = json.loads((root / "proposal.json").read_text())
        rows = review.read_household_list(root / review.HOUSEHOLD_LIST)
        diagnostics, summary = good["diagnostics"], good["summary"]

        def shifted(result):
            # One person of code 3 counts as code 2 before the rule. The
            # bounds still hold: code 1 and code 5 keep their changes, and
            # no other code gains.
            changed = copy.deepcopy(result)
            rows_before = changed["diagnostics"]["household_head_before"]["distribution"]
            self.assertEqual((2, 3), (rows_before[1]["code"], rows_before[2]["code"]))
            rows_before[1]["rows"] += 1
            rows_before[2]["rows"] -= 1
            return changed

        bad = shifted(good)
        # Without the rows, the bounds do not find the shift.
        review._check_head_before(bad["diagnostics"], summary, "relationharm", proposal)
        # With the rows, the check is exact and refuses it.
        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "valid summary before the head rule"):
            review._check_head_before(bad["diagnostics"], summary, "relationharm",
                                      proposal, rows=rows)
        # The other direction: the true summary passes with the rows.
        review._check_head_before(diagnostics, summary, "relationharm", proposal,
                                  rows=rows)
        # The card reads the rows of the file and gives a fail line for the
        # shifted summary, and the count line for the true one.
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        line = review._household_list_line(screen, bad["diagnostics"], root, bad)
        self.assertEqual(1, len(line))
        self.assertIn(review.HOUSEHOLD_LIST_DIFFERS, line[0])
        self.assertEqual(["people listed in household-heads.csv             4"],
                         review._household_list_line(screen, diagnostics, root, good))
        # The save refuses the shifted summary, and it writes nothing.
        real = review.persist_checked_attempt

        def persist(root, checked, *, execution_display=None, **others):
            display = copy.deepcopy(dict(execution_display))
            distribution = display["household_head_before"]["distribution"]
            distribution[1]["rows"] += 1
            distribution[2]["rows"] -= 1
            return real(root, checked, execution_display=display, **others)

        with mock.patch.object(review, "persist_checked_attempt", persist):
            with self.assertRaisesRegex(review.ProposalReviewError,
                                        "valid summary before the head rule"):
                self.attempt(**self.TIES, name="shifted")
        for artifact in (review.HOUSEHOLD_LIST, review.RESULT_RECORD):
            self.assertFalse((self.root_of("shifted") / artifact).exists())

    def test_the_exact_check_on_random_households(self):
        # 200 random invented datasets: the rows of the rule always turn the
        # counts before the rule into the counts after it.
        draw = random.Random(20261004)
        for case in range(200):
            rel, hhid, pid, male, age = [], [], [], [], []
            for house in range(draw.randint(1, 10)):
                for person in range(draw.randint(1, 5)):
                    rel.append(draw.choice([1, 1, 2, 3, 4, 5, 6, 99, None]))
                    hhid.append(f"h{house}")
                    pid.append(f"p{house}-{person}")
                    male.append(draw.choice([0, 1, None]))
                    age.append(draw.choice([20, 30, 40, None]))
            values, _counts, rows = listed(rel, hhid, pid, male, age)
            with self.subTest(case=case):
                self.assertTrue(review._rows_fit_head_before(
                    summary_of(rel), summary_of(values), rows))
                if rows:
                    # The other direction: one row less does not fit when
                    # it changed a code.
                    moved = [row for row in rows if row[2] != row[3]]
                    if moved:
                        fewer = [row for row in rows if row is not moved[0]]
                        self.assertFalse(review._rows_fit_head_before(
                            summary_of(rel), summary_of(values), fewer))


def summary_of(values):
    """A codes summary of relationharm values, by hand: codes 1 to 6,
    Missing (None) and the values outside the codes."""
    codes = {code: 0 for code in range(1, 7)}
    missing = other = 0
    for value in values:
        if value is None:
            missing += 1
        elif value in codes:
            codes[value] += 1
        else:
            other += 1
    return {"distribution": [{"code": code, "rows": rows}
                             for code, rows in codes.items()]
            + [{"code": None, "rows": missing}],
            "unexpected_rows": other}


class TheAgentToolTests(reads.FileReadCase):
    """Added (fixer): the file tool and the document facts of the
    harmonization agents refuse household-heads.csv, wherever it is, and
    give no id. Owner, 2026-10-03: "the household id should he stored
    somewhere but not in the output"."""

    HEADS = ("hhid,pid,before,after,reason\n"
             f"{HHID_SENTINEL[0]},{PID_SENTINEL[0]},2,1,no head\n")

    def plant(self):
        path = self.root / "Doc" / "Questionnaires" / "household-heads.csv"
        path.write_text(self.HEADS, encoding="utf-8")
        self.shared["questionnaires"]["files"].append(
            reads.file_entry(path, self.root, "heads"))
        self.task["shared_payload"]["sha256"] = session_tests._shared_sha(self.shared)
        return path

    def assert_free(self, text):
        for value in (*HHID_SENTINEL, *PID_SENTINEL):
            self.assertNotIn(value, text)

    def test_the_file_tool_refuses_the_household_list(self):
        path = self.plant()
        provider = self.provider()
        for arguments in ({}, {"part": 1}, {"search": HHID_SENTINEL[0]}):
            with self.subTest(arguments=arguments):
                reply, _found = self.call(provider, document_id="heads", **arguments)
                self.assertEqual(household_guard.REFUSAL, reply["reason"])
                self.assert_free(json.dumps(reply))
        answer = provider.dispatch(section_session.FILE_TOOL,
                                   {"document_id": "heads"})
        self.assertIn(household_guard.REFUSAL, answer)
        self.assert_free(answer)
        self.assertEqual(household_guard.REFUSAL, provider.file_text("heads"))
        # The document facts of the agents hold the reason and no row.
        facts = document_access._rows_facts(path, show_rows=True, book=None)
        self.assertEqual({"reason": household_guard.REFUSAL}, facts)
        # The other direction: a listed text file still reads.
        reply, _found = self.call(provider, document_id="notes")
        self.assertIn("Invented note one", json.dumps(reply))
        facts = document_access._rows_facts(
            self.root / "Doc" / "Questionnaires" / "notes.txt",
            show_rows=True, book=None)
        self.assertIn("Invented note one", json.dumps(facts))

    def test_the_file_tool_refuses_a_renamed_copy(self):
        """Added (2026-10-03, guard round 2): a copy of the list with
        another name and extension is refused by its header line, and it
        gives no id. The guard tests of the other tool families are in
        Codes/readiness/tests/test_household_guard_header.py."""
        copies = []
        for number, name in enumerate(("q1.txt", "data.csv", "report.xml")):
            path = self.root / "Doc" / "Questionnaires" / name
            path.write_text(self.HEADS, encoding="utf-8")
            document_id = f"copy{number}"
            self.shared["questionnaires"]["files"].append(
                reads.file_entry(path, self.root, document_id))
            copies.append((document_id, path))
        self.task["shared_payload"]["sha256"] = session_tests._shared_sha(self.shared)
        provider = self.provider()
        for document_id, path in copies:
            for arguments in ({}, {"part": 1}, {"search": HHID_SENTINEL[0]}):
                with self.subTest(copy=path.name, arguments=arguments):
                    reply, _found = self.call(provider, document_id=document_id,
                                              **arguments)
                    self.assertEqual(household_guard.REFUSAL, reply["reason"])
                    self.assert_free(json.dumps(reply))
            answer = provider.dispatch(section_session.FILE_TOOL,
                                       {"document_id": document_id})
            self.assertIn(household_guard.REFUSAL, answer)
            self.assert_free(answer)
            self.assertEqual(household_guard.REFUSAL,
                             provider.file_text(document_id))
            facts = document_access._rows_facts(path, show_rows=True, book=None)
            self.assertEqual({"reason": household_guard.REFUSAL}, facts)
        # The other direction: a listed text file still reads.
        reply, _found = self.call(provider, document_id="notes")
        self.assertIn("Invented note one", json.dumps(reply))


class TheDataBoundaryTests(HeadAttempt):
    """household-heads.csv holds the hhid and the pid, at the owner's
    request. No payload, prompt, request log, other record or screen line
    holds a value of it."""

    def sentinel_attempt(self):
        root = self.attempt(**self.TIES, hhid=HHID_SENTINEL, pid=PID_SENTINEL)
        text = self.file_text(root)
        # The file holds the ids, so the tests below can fail.
        for value in (*HHID_SENTINEL, *PID_SENTINEL[:3], PID_SENTINEL[4]):
            self.assertIn(value, text)
        return root

    def assert_free(self, text, where):
        for value in (*HHID_SENTINEL, *PID_SENTINEL):
            self.assertNotIn(value, text, where)

    def test_the_card_and_every_record_for_the_model_hold_no_id(self):
        root = self.sentinel_attempt()
        self.assert_free("\n".join(self.case.card(root)), "the card")
        self.assert_free(json.dumps(review.conversation_facts(root), default=str),
                         "the card facts of the [s] conversation")
        self.assert_free(json.dumps(review.revision_context(root), default=str),
                         "the revision context of a new attempt")
        for path in sorted(self.case.harmonization.rglob("*")):
            if path.is_file() and path.name != review.HOUSEHOLD_LIST:
                self.assert_free(path.read_text(encoding="utf-8", errors="replace"),
                                 str(path))

    def test_no_payload_prompt_or_request_log_holds_a_value_of_the_file(self):
        # A household-heads.csv with the invented ids sits in the Work folder
        # of a GEO run. The run builds its payload, runs the find and the
        # fill, and [s] opens a card conversation. No prompt, tool list,
        # payload, request log or screen line holds an id of the file.
        attempt = self.sentinel_attempt()
        run = run_tests.SectionRunTests("test_yes_runs_find_fill_and_two_cards")
        run.setUp()
        self.addCleanup(run.doCleanups)
        planted = run.work / "variables" / "relationharm" / "attempts" / attempt.name
        shutil.copytree(attempt, planted)
        sent: list[str] = []

        class Recording(run_tests.Script):
            def factory(self, provider, system, tools, dispatch, *, observer=None):
                sent.append(json.dumps({"system": system, "tools": tools},
                                       default=str))
                return super().factory(provider, system, tools, dispatch,
                                       observer=observer)

        script = Recording()
        code, lines = run.front_door(script, "yes", "s", run_tests.NOTE, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, and the scripted agent calls request_change, so the question
        # session and the change session are two conversations. The test
        # asserted one. The value checks below now cover both sessions.
        # CHANGED (2026-10-27, the card agent): one session again, so one
        # conversation. The value checks are the same. Owner, 2026-10-26:
        # "Yes please" (one session).
        self.assertEqual(1, len(run.talks(script)))
        self.assertIn(HHID_SENTINEL[0],
                      (planted / review.HOUSEHOLD_LIST).read_text(encoding="utf-8"))
        self.assert_free("\n".join(lines), "the screen")
        self.assertTrue(sent)
        self.assert_free("\n".join(sent), "a system prompt or a tool list")
        openings = [json.dumps(opening) for record in script.sessions
                    for opening in record["openings"]]
        self.assertGreaterEqual(len(openings), 3)
        self.assert_free("\n".join(openings), "a request")
        checked = 0
        for path in sorted(run.work.rglob("*")):
            if path.is_file() and path.name != review.HOUSEHOLD_LIST:
                self.assert_free(path.read_text(encoding="utf-8", errors="replace"),
                                 str(path))
                checked += 1
        names = {path.name for path in run.work.rglob("*") if path.is_file()}
        self.assertTrue(any(name.endswith(".jsonl") for name in names), names)
        self.assertTrue((run.work / "payloads").is_dir())
        self.assertGreater(checked, 10)


class TheDocumentTests(unittest.TestCase):
    """SECURITY.md and CHANGELOG.md state the exception with the owner's
    words."""

    WORDS = ("the household id should he stored somewhere but not in the output "
             "bec its too long but if i pull it up i should be able to see the hhid")

    def test_security_and_changelog_state_the_exception(self):
        for name in ("SECURITY.md", "CHANGELOG.md"):
            with self.subTest(document=name):
                text = " ".join((REPO / name).read_text(encoding="utf-8").split())
                self.assertIn("household-heads.csv", text)
                self.assertIn(self.WORDS, text)


if __name__ == "__main__":
    unittest.main()
