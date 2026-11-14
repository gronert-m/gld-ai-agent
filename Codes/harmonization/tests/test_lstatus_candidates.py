"""The codings of lstatus on the second look (the tools test_coding and
use_coding of second_look.py, and candidate_figures and rank of
ilo_approach.py). Added (2026-11-14, lstatus candidates). Owner, 2026-11-13:
"whichever one of those can replicate the closest should be used".
Every survey row, weight, code, ILOSTAT count, word and figure here is
INVENTED. The whole-run tests use the invented survey of 420 people of
test_second_look, where the fill codes the people who wait to start a job as
outside the labor force. A scripted model answers every session, so no test
makes a model call or a network call. (C) marks an assertion that a check
catches the fault, (W) an assertion that correct work gets through.
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import ilo_approach  # noqa: E402
import proposal_review as review  # noqa: E402
import readiness_chat  # noqa: E402
import second_look as sl  # noqa: E402
import test_ilo_approach as tia  # noqa: E402
import test_second_look as tsl  # noqa: E402


def setUpModule() -> None:
    tsl.setUpModule()


def tearDownModule() -> None:
    tsl.tearDownModule()


AGAINST = "GLD uses the reference week of the survey."
FIELDS = {"reason_for_change": "The starters wait for a job that they found (q_wait).",
          "cause": "The fill coded the starters as outside the labor force.",
          "cause_kind": sl.VALID_INCLUSION}


def coding(document_id, words, *, defensible=True, against=None):
    arguments = {"variable": "lstatus", "words": words,
                 "reason": "The questionnaire asks q_wait of the people who do not search.",
                 "defensible": defensible, "own_use_work": False,
                 "patch": tia.lstatus_patch(document_id)}
    if against:
        arguments["against"] = against
    return (sl.TEST_TOOL, arguments)


def use(number):
    return (sl.USE_TOOL, {"variable": "lstatus", "number": number, **FIELDS})


class TheWholeRunTests(tsl.BigRunCase):
    """Tests 1 and 2: the codings in the whole run."""

    def run_look(self, look):
        script = tsl.LookScript()
        script.look_with = look
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        replies = [reply for item in script.sessions_of(sl.LOOK_TASK)
                   if "lstatus" in [entry["variable"] for entry in
                                    item["opening"]["second_look"]["variables"]]
                   for reply in item["replies"]]
        return self.current("lstatus"), self.record("lstatus"), replies, lines

    def test_code_uses_the_closest_defensible_coding_with_one_submit(self):
        def look(opening):
            document = tsl.document_of(opening)
            return [[coding(document, "The starters are unemployed."),
                     coding(document, "Any search in the last 12 months counts.",
                            defensible=False, against=AGAINST),
                     use(2),
                     tsl.submit("lstatus", tsl.looked_lstatus(document), **FIELDS),
                     *tsl.others(opening, "lstatus")],
                    [use(1)]]

        attempt, record, replies, _lines = self.run_look(look)
        # (C) A coding that is not defensible is not used, and a plain
        # submit after a test is refused.
        self.assertEqual(sl.NOT_CLOSEST.format(number=2, winner=1), replies[2]["reason"])
        self.assertEqual(sl.USE_FIRST.format(variable="lstatus"), replies[3]["reason"])
        # (W) The accepted proposal has the route of coding 1.
        self.assertEqual("changed", record["outcome"])
        route = tsl.looked_lstatus("x")["construction"]["routes"][2]
        self.assertEqual(route, review._accepted_proposal(attempt)["construction"]["routes"][2])
        # (W) The record holds the fill as coding 0 and the two tests, with the
        # figures of code for the three counts and the three rates.
        value = record[ilo_approach.CANDIDATES]
        self.assertEqual([0, 1, 2], [row["number"] for row in value["rows"]])
        self.assertEqual((1, [], 1, None), (value["winner"], value["close"], value["used"],
                                             value["icls_v"]))
        fill, first, second = value["rows"]
        for row in value["rows"]:
            self.assertEqual(3, len(row["counts"]))
            self.assertEqual(3, len(row["rates"]))
        self.assertLess(first["distance"], fill["distance"])
        rate = {item["key"]: item for item in first["rates"]}["unemployment_rate"]
        self.assertEqual((33.3, 33.3), (rate["ours"], rate["ilostat"]))
        self.assertEqual((False, AGAINST), (second["defensible"], second["against"]))
        self.assertNotIn("patch", first)

    def test_a_cut_session_leaves_the_fill_and_the_seventh_test_is_refused(self):
        def look(opening):
            document = tsl.document_of(opening)
            return [[*[coding(document, f"Coding {number}.")
                       for number in range(1, ilo_approach.MAX_CANDIDATES + 2)],
                     *tsl.others(opening, "lstatus")]]

        attempt, record, replies, _lines = self.run_look(look)
        # (C) The seventh test names the limit.
        limit = sl.CODING_LIMIT.format(limit=ilo_approach.MAX_CANDIDATES, variable="lstatus")
        self.assertEqual(limit, replies[ilo_approach.MAX_CANDIDATES]["reason"])
        self.assertEqual("6 of 6", replies[ilo_approach.MAX_CANDIDATES - 1]["tested"])
        # (W) No coding was used, so the fill's proposal stays.
        self.assertEqual("stopped", record["outcome"])
        fill = attempt.parent / record["fill_attempt"]
        self.assertEqual(review._accepted_proposal(fill)["construction"],
                         review._accepted_proposal(attempt)["construction"])
        value = record[ilo_approach.CANDIDATES]
        self.assertEqual((7, None), (len(value["rows"]), value["used"]))


ILO = {"employed": 1000, "unemployed": 100, "outside": 900}


def part(employed, unemployed, outside):
    """An INVENTED counts table of ilostat_part."""
    ours = {"employed": employed, "unemployed": unemployed, "outside": outside}

    def rates(held):
        force, people = held["employed"] + held["unemployed"], sum(held.values())
        return {"unemployment_rate": 100.0 * held["unemployed"] / force,
                "employment_to_population": 100.0 * held["employed"] / people,
                "labor_force_participation": 100.0 * force / people}

    mine, theirs = rates(ours), rates(ILO)
    return {"held": True, "counts": {
        "rows": [{"key": key, "label": key, "ours": ours[key], "ilo": ILO[key]}
                 for key in ILO],
        "shares": [{"key": key, "label": key, "ours": mine[key], "ilo": theirs[key]}
                   for key in mine],
        "people": "aged 15+"}}


class TheRankTests(unittest.TestCase):
    """Test 3: the figures, the rank and the tool contract."""

    def test_the_rank_compares_three_counts_and_the_rates(self):
        tables = {"c1": part(800, 100, 1100), "c2": part(990, 104, 906),
                  "c3": part(1000, 60, 940), "c4": part(988, 104, 908)}
        with mock.patch.object(ilo_approach.draft_results, "ilostat_part",
                               side_effect=lambda _v, column, *_a, **_k: tables[column[0]]):
            found = {name: ilo_approach.candidate_figures("lstatus", [name], None, year=2024,
                                                          cache={})
                     for name in tables}

        def row(number, name, defensible=True):
            return {"number": number, "defensible": defensible,
                    "distance": found[name]["distance"]}

        self.assertEqual((64.2, 6.9, 49.8), tuple(found[name]["distance"]
                                                  for name in ("c1", "c2", "c3")))
        # (C) c3 matches the employed count, but it misses the unemployed
        # count by 40 percent, so it loses.
        self.assertEqual(2, ilo_approach.rank([row(1, "c3"), row(2, "c2")])["winner"])
        # (C) A closer coding that is not defensible never wins.
        self.assertEqual({"winner": 1, "close": []},
                         ilo_approach.rank([row(1, "c1"), row(2, "c2", False)]))
        # (W) Two codings within CLOSE are close.
        self.assertLess(found["c4"]["distance"] - found["c2"]["distance"],
                        ilo_approach.CLOSE)
        self.assertLess(found["c2"]["distance"], found["c4"]["distance"])
        self.assertEqual({"winner": 2, "close": [4]},
                         ilo_approach.rank([row(2, "c2"), row(4, "c4"), row(1, "c1")]))

    def test_the_two_tools_pass_both_conversions(self):
        tools = sl.coding_schemas(["lstatus"])
        for convert in (readiness_chat.to_responses_tools, readiness_chat.to_openai_tools):
            self.assertEqual(2, len(convert(list(tools))), convert.__name__)


if __name__ == "__main__":
    unittest.main()
