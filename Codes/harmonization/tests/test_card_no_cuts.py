"""No "..." cuts on the card (2026-10-08).

Added (2026-10-08, card no cuts). The owner's words, 2026-10-08: on the
mockup of the SOURCE block, "Yes tahts perfect!"; on "codes used", "i like
it that way like horizontal because that saves space... but we don't like
trunctation.... dont put ..." and "lets show all the codes per variable and
maybe we should add whites space. so up the limit is up to 50 codes".

* SOURCE: the question wraps at its words inside the question column (35
  wide, the next lines 32 spaces in), with no "...". The page stays on the
  first line. A short question keeps one line. The source variable and kind
  columns keep their width and wrap the same way.
* "codes used" in its horizontal form (the route cards): one line for each
  column, "e1   1 = Yes, 2 = No". It shows every code of a column up to 50
  (CODES_USED_LIMIT); above 50 the line ends with "and N more codes". No
  code, label or column name is cut with "...". The line wraps between two
  codes, never inside "code = label"; a pair longer than the line wraps at
  its words. One blank line separates two columns.
* "codes used" in its vertical form (the lstatus card): one code a line,
  "  1 = Yes". The same limit of 50 codes; above 50, "(N more codes in the
  profile)". A long label wraps onto the next lines, under the label, and
  a long variable label wraps inside its parentheses. Nothing is cut with
  "...".

Every column, question and label in here is invented. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import textwrap
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402

LONG_QUESTION = ("Is [NAME] currently attending school, college or any other "
                 "educational institution?")
SHORT_QUESTION = "Age?"


def source_proposal(text, *, sources=None, page=7):
    """An invented proposal with one question bound to one column."""
    return {
        "variable": "school",
        "questions": [{"id": "q1", "printed_id": "B5", "page": page,
                       "text_en": text}],
        "sources": sources or [{"id": "s2q5", "kind": "raw_answer"}],
        "bindings": [{"question_id": "q1", "source_ids": ["s2q5"],
                      "status": "matched"}],
    }


class TheSourceTests(unittest.TestCase):
    """SOURCE wraps its cells and cuts nothing."""

    def lines(self, proposal):
        return review._source_lines(proposal, Path("."))

    def test_a_long_question_wraps_with_no_cut(self):
        lines = self.lines(source_proposal(LONG_QUESTION))
        self.assertEqual([
            "source variable kind            question                            page",
            's2q5            raw answer      B5 "Is [NAME] currently attending   7',
            "                                school, college or any other",
            '                                educational institution?"',
        ], lines)
        self.assertFalse(any("..." in line for line in lines), lines)
        # The whole question shows, in the question column only.
        pieces = [line[32:].rstrip() for line in lines[1:]]
        pieces[0] = pieces[0][:35].rstrip()
        self.assertEqual(f'B5 "{LONG_QUESTION}"', " ".join(pieces))
        self.assertTrue(all(len(piece) <= 35 for piece in pieces), pieces)
        # The page is on the first line of the row and on no other line.
        self.assertTrue(lines[1].endswith(" 7"), lines[1])
        self.assertFalse(any(line.endswith("7") for line in lines[2:]), lines)

    def test_a_short_question_keeps_one_line(self):
        lines = self.lines(source_proposal(SHORT_QUESTION, page=3))
        cell = 'B5 "Age?"'
        self.assertEqual([
            "source variable kind            question                            page",
            f"{'s2q5':<16}{'raw answer':<16}{cell:<36}3",
        ], lines)
        # A question of exactly 35 characters keeps one line too.
        exact = "x" * (35 - len('B5 ""'))
        lines = self.lines(source_proposal(exact))
        self.assertEqual(2, len(lines), lines)
        self.assertEqual(f'B5 "{exact}" 7', lines[1][32:])

    def test_a_long_kind_and_name_wrap_in_their_columns(self):
        sources = [{"id": "s2q5", "kind": "raw_answer"},
                   {"id": "G5_Type_of_employment_sought",
                    "kind": "provided_classification"}]
        lines = self.lines(source_proposal(SHORT_QUESTION, sources=sources))
        self.assertEqual([
            f"{'G5_Type_of_':<16}{'provided':<16}"
            f"{'(not asked: NSO-derived)':<36}-",
            f"{'employment_':<16}classification",
            "sought",
        ], lines[2:])
        self.assertFalse(any("..." in line for line in lines), lines)
        # The other direction: the columns keep their width of 16.
        self.assertEqual("s2q5            raw answer      B5", lines[1][:34])

    def test_an_approved_gld_row_keeps_its_line(self):
        proposal = source_proposal(SHORT_QUESTION)
        proposal["construction"] = {"detail_variable": "educat7",
                                    "key_variable": "hhid"}
        lines = self.lines(proposal)
        self.assertEqual([f"{'educat7':<16}{'approved GLD':<16}{'-':<36}-",
                          f"{'hhid':<16}{'approved GLD':<16}{'-':<36}-"],
                         lines[2:])


def column(name, labels, kind="numeric"):
    """An invented enumerated column of the saved profile."""
    return {"variable": name, "kind": kind, "status": "enumerated",
            "withheld_reason": None,
            "values": [{"raw_value": code, "effective_value_label": label}
                       for code, label in labels.items()]}


def numbered(count):
    return {code: f"Label {code}" for code in range(1, count + 1)}


class TheHorizontalCodesTests(unittest.TestCase):
    """"codes used" of a route card: horizontal, whole, up to 50 codes."""

    def compact(self, profile, used):
        with mock.patch.object(review, "_profile_columns", return_value=profile):
            return review._compact_codes_lines({}, used, Path("profile"))

    def joined(self, lines):
        return " ".join(line.strip() for line in lines)

    def assert_every_pair_on_one_line(self, lines, labels):
        for code, label in labels.items():
            pair = re.compile(rf"(^| ){code} = {re.escape(label)}(,|$)")
            self.assertTrue(any(pair.search(line.strip()) for line in lines),
                            (code, lines))

    def test_13_to_50_codes_all_show_with_no_more(self):
        for count in (13, 30, 50):
            with self.subTest(count=count):
                lines = self.compact([column("e3", numbered(count))], [("e3", 1)])
                self.assert_every_pair_on_one_line(lines, numbered(count))
                text = self.joined(lines)
                self.assertNotIn("more", text)
                self.assertNotIn("...", text)
                self.assertTrue(lines[1].startswith("e3   1 = Label 1, 2 = Label 2,"),
                                lines)
                self.assertTrue(text.endswith(f"{count} = Label {count}"), text)
        self.assertEqual(50, review.CODES_USED_LIMIT)

    def test_51_codes_show_50_and_one_more_code(self):
        lines = self.compact([column("e3", numbered(51))], [("e3", 1)])
        self.assert_every_pair_on_one_line(lines, numbered(50))
        text = self.joined(lines)
        self.assertTrue(text.endswith("50 = Label 50, and 1 more code"), text)
        self.assertNotIn("51 = Label 51", text)
        # The other direction: more than one code left gives "codes".
        lines = self.compact([column("e3", numbered(53))], [("e3", 1)])
        self.assertTrue(self.joined(lines).endswith("and 3 more codes"), lines)

    def test_no_code_or_label_is_cut(self):
        long_label = ("An invented answer with many words that is longer than "
                      "one whole line of the card on its own")
        labels = {1: "Yes", 2: long_label, 3: "No"}
        lines = self.compact([column("e1", labels)], [("e1", 1)])
        text = "\n".join(lines)
        self.assertNotIn("...", text)
        # The long pair starts a new line and wraps at its words. The next
        # pair follows on its last line, because it fits there.
        room = review.LINE_LIMIT - review.CARD_LABEL - 4 - len("e1   ")
        pieces = textwrap.wrap(f"2 = {long_label},", room)
        self.assertGreater(len(pieces), 1, pieces)
        self.assertEqual(["codes used", "e1   1 = Yes,",
                          *["     " + piece for piece in pieces[:-1]],
                          "     " + pieces[-1] + " 3 = No"], lines)
        self.assertIn(f"2 = {long_label}, 3 = No", self.joined(lines))
        # A long string code shows whole too.
        code = "AN_INVENTED_LONG_STRING_CODE"
        lines = self.compact([column("e1", {code: "Other"}, kind="string")],
                             [("e1", code)])
        self.assertIn(f'"{code}" = Other', "\n".join(lines))
        self.assertNotIn("...", "\n".join(lines))

    def test_a_line_breaks_between_two_codes(self):
        labels = {code: f"An invented answer {code}" for code in range(1, 13)}
        lines = self.compact([column("e2", labels)], [("e2", 1)])
        self.assertGreater(len(lines), 2, lines)
        self.assert_every_pair_on_one_line(lines, labels)
        room = review.LINE_LIMIT - review.CARD_LABEL - 4 - len("e2   ")
        for line in lines[1:]:
            self.assertLessEqual(len(line), len("e2   ") + room, line)
            # Each line holds whole pairs: it starts with a code and ends
            # with a label and its comma.
            self.assertRegex(line[5:], r"^\d+ = .*\d,?$")

    def test_a_blank_line_separates_two_columns(self):
        profile = [column("e1", {1: "Yes", 2: "No"}),
                   column("e22", {1: "Primary", 2: "Secondary"})]
        lines = self.compact(profile, [("e1", 1), ("e22", 2)])
        self.assertEqual(["codes used", "e1    1 = Yes, 2 = No", "",
                          "e22   1 = Primary, 2 = Secondary"], lines)
        # The other direction: one column has no blank line.
        lines = self.compact(profile, [("e1", 1)])
        self.assertEqual(["codes used", "e1   1 = Yes, 2 = No"], lines)

    def test_a_long_column_name_shows_whole(self):
        name = "G5_Type_of_employment_sought"
        profile = [column(name, {1: "Yes", 2: "No"}),
                   column("e1", {1: "Yes", 2: "No"})]
        lines = self.compact(profile, [(name, 1), ("e1", 1)])
        self.assertEqual(["codes used", name, " " * 23 + "1 = Yes, 2 = No", "",
                          "e1" + " " * 21 + "1 = Yes, 2 = No"], lines)
        self.assertNotIn("...", "\n".join(lines))

    def test_a_withheld_column_keeps_its_reason(self):
        # The privacy gate does not change.
        profile = [{"variable": "e9", "status": "withheld",
                    "withheld_reason": "more_than_40_distinct_values",
                    "values": []}]
        self.assertEqual(["codes used",
                          "e9   codes not listed (more than 40 distinct values)"],
                         self.compact(profile, [("e9", 1)]))


class TheVerticalCodesTests(unittest.TestCase):
    """"codes used" of the lstatus card: one code a line, up to 50 codes."""

    def legend(self, profile, used, payload_columns=None):
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        held = None if payload_columns is None else (
            {"columns": payload_columns}, Path("shared-section.json"))
        with mock.patch.object(review, "_profile_columns", return_value=profile), \
                mock.patch.object(review, "_shared_payload", return_value=held):
            return review._codes_lines(screen, {}, used, Path("profile"))

    def test_13_to_50_codes_all_show_with_no_more(self):
        for count in (13, 50):
            with self.subTest(count=count):
                lines = self.legend([column("q1", numbered(count))], [("q1", 1)])
                self.assertEqual(["codes used", "q1",
                                  *[f"  {code} = Label {code}"
                                    for code in range(1, count + 1)]], lines)

    def test_51_codes_show_50_and_one_more_code(self):
        lines = self.legend([column("q1", numbered(51))], [("q1", 1)])
        self.assertEqual(["codes used", "q1",
                          *[f"  {code} = Label {code}" for code in range(1, 51)],
                          "  (1 more code in the profile)"], lines)
        # The other direction: more than one code left gives "codes".
        lines = self.legend([column("q1", numbered(53))], [("q1", 1)])
        self.assertEqual("  (3 more codes in the profile)", lines[-1])
        self.assertEqual(2 + 50 + 1, len(lines))

    def test_a_long_label_wraps_under_the_label(self):
        long_label = ("An invented answer with many words that is longer than "
                      "one whole line of the card on its own")
        lines = self.legend([column("q1", {1: "Yes", 7: long_label})], [("q1", 1)])
        self.assertEqual("  1 = Yes", lines[2])
        pair = lines[3:]
        self.assertGreater(len(pair), 1, pair)
        self.assertTrue(pair[0].startswith("  7 = An invented answer"), pair)
        # The next lines start under the label, after "  7 = ".
        self.assertTrue(all(line.startswith(" " * 6) and line[6] != " "
                            for line in pair[1:]), pair)
        self.assertEqual(f"7 = {long_label}", " ".join(line.strip() for line in pair))
        self.assertTrue(all(len(line) <= review.COLUMN_LINE_ROOM for line in lines))
        self.assertFalse(any("..." in line for line in lines), lines)

    def test_a_long_code_shows_whole(self):
        code = "AN_INVENTED_LONG_STRING_CODE"
        lines = self.legend([column("q1", {code: "Other"}, kind="string")],
                            [("q1", code)])
        self.assertEqual(f'  "{code}" = Other', lines[2])
        self.assertFalse(any("..." in line for line in lines), lines)

    def test_a_long_variable_label_below_the_name_wraps(self):
        name = "A_very_long_invented_column_name_" * 2
        label = "An invented variable label that goes on and on " * 3
        lines = self.legend([column(name, {1: "Yes"})], [(name, 1)],
                            [{"variable": name, "variable_label": label.strip()}])
        start = lines.index(name) + 1
        end = next(index for index in range(start, len(lines))
                   if lines[index].endswith(")"))
        head = lines[start:end + 1]
        self.assertGreater(len(head), 1, head)
        self.assertTrue(head[0].startswith("  ("), head)
        self.assertTrue(all(line.startswith("   ") and line[3] != " "
                            for line in head[1:]), head)
        self.assertEqual(f"({label.strip()})", " ".join(line.strip() for line in head))
        self.assertFalse(any("..." in line for line in lines), lines)
        self.assertTrue(all(len(line) <= review.COLUMN_LINE_ROOM for line in lines))
        # The other direction: a short label stays on the line of the name.
        lines = self.legend([column("q1", {1: "Yes"})], [("q1", 1)],
                            [{"variable": "q1", "variable_label": "Worked"}])
        self.assertEqual(["codes used", "q1 (Worked)", "  1 = Yes"], lines)


if __name__ == "__main__":
    unittest.main()
