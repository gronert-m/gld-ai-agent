"""The card lists every code of a crosswalk list and of the pad direction.

Owner, 2026-11-14: "No text cut please, no interruptions, none of these
rules of this nature. Card text should flow to no limit." The split codes
and the codes that are not in the table of a crosswalk kept 12 codes. The
pad-direction flag kept 20 codes. The card now lists every code.

Each code, column and count here is INVENTED. The crosswalk table is the
real public table isic31_isic4 in Codes/tools/resources. No model call and
no network call happen. Each record goes through the real executor, the
diagnostics of result.json, a JSON round trip and the check of result.json.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import constructions  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
from test_constructions import pad_proposal  # noqa: E402
from test_crosswalk import crosswalk_proposal  # noqa: E402

LINKS = constructions.classifications.crosswalk_links("isic31_isic4")
SPLIT = sorted(code for code, targets in LINKS.items() if len(targets) >= 2)
ABSENT = [f"{number}" for number in range(9901, 9999) if f"{number}" not in LINKS]
CODE_ROW = re.compile(r"^ +([0-9]{4}) ")


def card(proposal, values):
    """The card lines of an INVENTED column and the diagnostics of its
    result.json, after the check that the write and the read of result.json
    use."""
    display = executor.execute_variable(proposal, {"raw_value": values},
                                        column_types={"raw_value": "string"}).display
    diagnostics = json.loads(json.dumps(review._variable_diagnostics(display)))
    review._check_crosswalk(diagnostics, proposal)
    review._check_pad_direction(diagnostics, proposal)
    screen = plan_page.Screen(say=lambda _text: None, plain=True)
    lines = review._classification_lines(screen, proposal, "invented rule",
                                         {"diagnostics": diagnostics}, None)
    return lines, diagnostics


def crosswalk_values(count):
    """``count`` split codes and ``count`` codes not in the table, the code
    of place n on n + 1 rows."""
    values = []
    for place in range(count):
        values += [SPLIT[place]] * (place + 1) + [ABSENT[place]] * (place + 1)
    return values


def rows_under(lines, head):
    """The codes of the rows under the flagged head line of one group."""
    start = next(place for place, line in enumerate(lines) if line.startswith(head))
    codes = []
    for line in lines[start + 1:]:
        match = CODE_ROW.match(line)
        if match is None:
            break
        codes.append(match.group(1))
    return codes


class CrosswalkCodeListTests(unittest.TestCase):
    def test_fifteen_split_codes_and_fifteen_absent_codes_show_whole(self):
        lines, diagnostics = card(crosswalk_proposal(table="isic31_isic4"),
                                  crosswalk_values(15))
        held = diagnostics["crosswalk"]
        self.assertEqual(15, len(held["split"]["listed"]))
        self.assertEqual(15, len(held["not_in_table"]["listed"]))
        self.assertEqual(sorted(SPLIT[:15]),
                         sorted(rows_under(lines, "flag split codes")))
        self.assertEqual(sorted(ABSENT[:15]),
                         sorted(rows_under(lines, "flag not in table")))
        self.assertFalse(any("more" in line for line in lines), lines)

    def test_three_codes_give_the_same_lines_as_before(self):
        lines, _diagnostics = card(crosswalk_proposal(table="isic31_isic4"),
                                   crosswalk_values(3))
        self.assertEqual([
            "invented rule",
            "one target     0 codes, 0 people",
            "flag split codes    3 codes, 6 people, blank (split rule: unresolved)",
            "                 0113         3 people, 10 targets",
            "                 0112         2 people, 7 targets",
            "                 0111         1 person, 11 targets",
            "flag not in table   3 codes, 6 people, blank",
            "                 9903         3 people",
            "                 9902         2 people",
            "                 9901         1 person",
            "flag version isic_4 (declared): the code list check did not run",
        ], lines)

    def test_a_list_longer_than_its_count_of_codes_is_refused(self):
        proposal = crosswalk_proposal(table="isic31_isic4")
        _lines, diagnostics = card(proposal, crosswalk_values(15))
        for group in ("split", "not_in_table"):
            with self.subTest(group=group):
                changed = copy.deepcopy(diagnostics)
                changed["crosswalk"][group]["codes"] = 14
                with self.assertRaises(review.ProposalReviewError):
                    review._check_crosswalk(changed, proposal)


class PadDirectionCodeListTests(unittest.TestCase):
    def test_twenty_five_codes_show_whole(self):
        codes = [str(111 + place) for place in range(25)]
        lines, diagnostics = card(pad_proposal(basis="undecided"), codes)
        self.assertEqual(25, len(diagnostics["pad_direction"]["codes"]))
        start = next(place for place, line in enumerate(lines)
                     if line.startswith("flag the pad direction"))
        flag = " ".join(lines[start:])
        self.assertEqual(codes, re.findall(r"\b1[0-9]{2}\b", flag.split(": ", 1)[1]))
        self.assertNotIn("more", flag)

    def test_three_codes_give_the_same_line_as_before(self):
        lines, _diagnostics = card(pad_proposal(basis="undecided"), ["111", "112", "113"])
        self.assertEqual([
            "invented rule",
            "flag version isic_4 (declared): the code list check did not run",
            "flag the pad direction decides the division of 3 codes (3 people): 111, 112,",
            "  113",
        ], lines)

    def test_a_list_longer_than_its_count_of_codes_is_refused(self):
        proposal = pad_proposal(basis="undecided")
        _lines, diagnostics = card(proposal, [str(111 + place) for place in range(25)])
        diagnostics["pad_direction"]["distinct_codes"] = 24
        with self.assertRaises(review.ProposalReviewError):
            review._check_pad_direction(diagnostics, proposal)


if __name__ == "__main__":
    unittest.main()
