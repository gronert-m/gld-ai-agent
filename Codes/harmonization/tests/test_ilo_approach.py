"""The ILO approach on the card (ilo_approach.py, the field ilo_approach of
keep_proposal in second_look.py, and the block ILO of proposal_review).

Added (2026-11-14, ILO approach). Owner, 2026-11-13: "Every set aside, call
it ILO approach in card, only when we decide not to use the ilo approach".
The owner approved the mockup ilo-approach-MOCKUP.md.

Every survey row, weight, age, code, label, ILOSTAT count, word and figure
here is INVENTED. The whole-run tests use the invented survey of 420 people
of test_second_look. A scripted model answers every session, so no test
makes a model call or a network call. (C) marks an assertion that a check
catches the fault, (W) an assertion that correct work gets through.
"""

from __future__ import annotations

import collections
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import draft_results as dr  # noqa: E402
import ilo_approach  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review as review  # noqa: E402
import second_look as sl  # noqa: E402
import shortlist  # noqa: E402
import template_adapter as adapter  # noqa: E402
import test_draft_results as tdr  # noqa: E402
import test_second_look as tsl  # noqa: E402


def setUpModule() -> None:
    tsl.setUpModule()


def tearDownModule() -> None:
    tsl.tearDownModule()


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


# The INVENTED educat7 of 2,000 people aged 30, each of weight 1,000, then
# 20 children with no educat7. Each code holds 150 people or more.
EDUCAT7 = [1] * 200 + [2] * 400 + [3] * 600 + [5] * 500 + [6] * 150 + [7] * 150 + [None] * 20
# The INVENTED ILOSTAT counts of people aged 25+ by ISCED-11 level.
EDU_COUNTS = {"EDU_ISCED11_TOTAL": 2_000_000, "EDU_ISCED11_X": 200_000,
              "EDU_ISCED11_1": 600_000, "EDU_ISCED11_2": 400_000,
              "EDU_ISCED11_3": 500_000, "EDU_ISCED11_4": 150_000,
              "EDU_ISCED11_6": 150_000}


def educat7_cache() -> dict:
    return {"year": 2024, shortlist.BLOCK: {"urls": [], "series": {
        "ILOSTAT POP_XWAP_SEX_AGE_EDU_NB_A": {
            "status": "found", "year": 2024, "data_source": tdr.SOURCE,
            "counts": EDU_COUNTS, "rows": {}}}}}


class TheFiguresTests(unittest.TestCase):
    """Test 1: code computes the five figures of each row with the weight."""

    def test_a_move_of_educat7_2_to_3_gives_the_five_figures_of_each_row(self):
        moved = [3 if value == 2 else value for value in EDUCAT7]
        drafts = tdr.drafts_of(weight=tdr.WEIGHT, age=tdr.AGE, ed_mod_age=[6] * 2020,
                               educat7=EDUCAT7)
        found = ilo_approach.figures("educat7", EDUCAT7, moved, drafts, year=2024,
                                     cache=educat7_cache())
        rows = {row["key"]: row for row in found["rows"]}
        # (W) Ours and the ILO approach are the weighted shares of the
        # people aged 25+; ILOSTAT is the share of its counts.
        self.assertEqual((30.0, 10.0, 10.0, 20.0, 0.0), tuple(
            rows["less_than_primary"][name]
            for name in ("ours", "approach", "ilostat", "gap_now", "gap_after")))
        self.assertEqual((30.0, 50.0, 50.0, -20.0, 0.0), tuple(
            rows["primary"][name]
            for name in ("ours", "approach", "ilostat", "gap_now", "gap_after")))
        self.assertEqual(25.0, rows["upper_secondary"]["approach"])
        self.assertEqual("1-2", rows["less_than_primary"]["codes"])
        self.assertEqual([[2, 3]], found["moves"])
        self.assertEqual("aged 25+", found["people"])
        # (W) The share of the ILO approach equals the share that the line
        # "recreated" gives for the same codes and people.
        after = tdr.drafts_of(weight=tdr.WEIGHT, age=tdr.AGE, ed_mod_age=[6] * 2020,
                              educat7=moved)
        line = sl.recreated_text(after, {"variable": "educat7",
                                         "spec": {"codes": ["1", "2"], "age_min": 25},
                                         "way": "codes 1 and 2"})
        self.assertTrue(line.startswith(f"{rows['less_than_primary']['approach']:.1f}% "),
                        line)
        # (C) A variable with no ILOSTAT table gets a fault and no row.
        none = ilo_approach.figures("urban", [1] * 2020, [2] * 2020, drafts, year=2024,
                                    cache=educat7_cache())
        self.assertEqual([], none.get("rows", []))
        self.assertTrue(none.get("fault"))


def lstatus_patch(document_id: str) -> list:
    """The INVENTED ILO approach of lstatus: the route of the people who
    wait to start a job (test_second_look.looked_lstatus), as a patch of the
    fill's proposal."""
    fill = tsl.fill_lstatus({"shared_payload": {"questionnaires": {"documents": [
        {"id": document_id}]}}})
    looked = tsl.looked_lstatus(document_id)
    patch = [{"op": "add", "path": f"/{name}/-", "value": item}
             for name in ("evidence", "sources", "questions", "bindings")
             for item in looked[name][len(fill[name]):]]
    patch.append({"op": "add", "path": "/construction/routes/2",
                  "value": looked["construction"]["routes"][2]})
    return patch


WORDS = "ILOSTAT counts the people who wait to start a job found as unemployed."
NOT_USED = "GLD codes a person who did not search as outside the labor force."
REASON = "The gap comes from the ILOSTAT definition of the starters."


class TheSetAsideTests(tsl.BigRunCase):
    """Tests 2, 3 and 5: a keep with ilo_approach in the whole run."""

    def run_keep(self, patch_of):
        script = tsl.LookScript()

        def look(opening):
            field = {"words": WORDS, "patch": patch_of(tsl.document_of(opening)),
                     "not_used": NOT_USED}
            name, arguments = tsl.keep("lstatus", sl.DEFINITION, REASON)
            return [[(name, {**arguments, "ilo_approach": field}),
                     *tsl.others(opening, "lstatus")]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        attempt = self.current("lstatus")
        record = self.record("lstatus")
        fill = attempt.parent / record["fill_attempt"]
        return attempt, fill, record, lines

    def test_a_keep_with_ilo_approach_leaves_the_coding_and_the_values(self):
        attempt, fill, record, _lines = self.run_keep(lstatus_patch)
        proposal = review._accepted_proposal(attempt)
        before = review._accepted_proposal(fill)
        # (W) The construction and the values of the result stay. The fill's
        # attempt has no result.json, so its values come from its proposal,
        # run in memory on the invented columns.
        self.assertEqual(digest(before["construction"]), digest(proposal["construction"]))
        data = tsl.columns()
        run = proposal_executor.execute_variable(
            before, data, column_types={name: "numeric" for name in data})
        counts = collections.Counter(run.result.after["lstatus"])
        held = sorted(([None if code != code else code, rows]
                       for code, rows in counts.items()), key=str)
        shown = sorted(([row["code"], row["rows"]]
                        for row in review._read_result(attempt)["summary"]["distribution"]),
                       key=str)
        self.assertEqual(digest(held), digest(shown))
        # (W) The record holds the approach with the figures of code, and the
        # talk gets it.
        self.assertEqual("kept", record["outcome"])
        value = record["ilo_approach"]
        self.assertNotIn("fault", value)
        rate = {row["key"]: row for row in value["rows"]}["unemployment_rate"]
        self.assertEqual((16.7, 33.3, 33.3), (rate["ours"], rate["approach"],
                                               rate["ilostat"]))
        self.assertEqual(value, review.second_look_facts(attempt)["ilo_approach"])

    def test_the_note_of_a_set_aside_holds_the_words_and_the_gap_of_code(self):
        attempt, fill, _record, lines = self.run_keep(lstatus_patch)
        proposal = review._accepted_proposal(attempt)
        added = proposal["limitations"][len(review._accepted_proposal(fill)["limitations"]):]
        # (W) One note, from code: the words, the move and the gap.
        self.assertEqual(1, len(added))
        note = added[0]["issue"]
        self.assertTrue(note.startswith("ILO approach not used. " + WORDS), note)
        self.assertIn("moves lstatus 3 to 2", note)
        # The gap comes from the rates before rounding: 1/6 against 1/3 is
        # 16.67 points, so the note and the second look both say 16.7.
        self.assertIn("closes the gap of 16.7 points in unemployment rate", note)
        self.assertTrue(note.endswith(NOT_USED), note)
        # (C) The definition note does not come too.
        self.assertFalse(any("difference in definitions or assumptions" in str(item)
                             for item in proposal["limitations"]))
        block = adapter._note_lines(proposal)
        self.assertTrue(any("ILO approach not used" in line for line in block))
        # (W) The card shows the block ILO and the NOTES words.
        text = tsl.flat("\n".join(lines))
        self.assertIn("approach set aside, not used.", text)
        self.assertIn("the ILO approach is set aside (block ILO)", text)

    def test_a_patch_that_the_transport_refuses_gives_a_fault_and_no_block(self):
        def refused(_document_id):
            return [{"op": "replace", "path": "/construction/strategy",
                     "value": "no_such_strategy"}]

        attempt, _fill, record, lines = self.run_keep(refused)
        # (C) The record holds a fault line, and the card has no block.
        self.assertEqual("kept", record["outcome"])
        self.assertTrue(record["ilo_approach"].get("fault"))
        # (C) The fault line is in plain words and names no Python class.
        self.assertEqual(ilo_approach.REFUSED, record["ilo_approach"]["fault"])
        self.assertNotIn("Error", record["ilo_approach"]["fault"])
        self.assertNotIn("rows", record["ilo_approach"])
        self.assertEqual([], ilo_approach.card_lines(
            None, attempt, review._accepted_proposal(attempt)))
        self.assertNotIn("approach set aside", tsl.flat("\n".join(lines)))
        # (W) The keep stays, with the definition note of before.
        note = review._accepted_proposal(attempt)["limitations"][-1]["issue"]
        self.assertIn("difference in definitions or assumptions", note)


class Screen:
    """The plain card screen of the mockup renderer."""

    marks = {"flag": "!", "hline": "-"}

    def __init__(self):
        self.out = []

    def c(self, _color, text):
        return text

    def blank(self):
        self.out.append("")

    def line(self, text, indent=0):
        self.out.append(" " * indent + text)

    def dim(self, text, indent=0):
        self.line(text, indent)


# The block ILO of the approved mockup, as the mockup renderer draws it with
# the real _block. The figures are INVENTED.
MOCKUP = """
------------------------------------------------------------------

ILO        approach set aside, not used. ILOSTAT counts any primary schooling as primary or
             higher. The ILO approach codes educat7 2 (primary incomplete) as 3 (primary).

                                               ours  ILO approach   ILOSTAT  gap now  gap after
           less than primary (educat7 1-2)     32.1          20.6      20.6    +11.5        0.0
           primary or lower secondary (3-4)    39.9          51.4      51.0    -11.1       +0.4

           not used: GLD defines educat7 2 as primary incomplete, and S2AQ4 gives the grade that
             the person completed.
           To use it, tell the card agent. It explains the change first and applies it when you
             pick it.
           ours: the result of this card with the approved weight, aged 25+. The ILO approach
             column is computed by code on the same people."""

# An INVENTED proposal of educat7 and the patch of its ILO approach.
PROPOSAL = {"variable": "educat7", "construction": {
    "strategy": "recode", "map": [{"from": 1, "to": 1}, {"from": 2, "to": 2}]},
    "limitations": []}
PATCH = [{"op": "replace", "path": "/construction/map/1/to", "value": 3}]


def mock_record(outcome="kept") -> dict:
    return {"schema_version": "1.0", "variable": "educat7", "outcome": outcome,
            "cause_kind": sl.DEFINITION, "reason": "the gap is a definition",
            "triggers": [], "ilo_approach": {
                "words": ("ILOSTAT counts any primary schooling as primary or higher. "
                          "The ILO approach codes educat7 2 (primary incomplete) as 3 "
                          "(primary)."),
                "patch": PATCH,
                "not_used": ("GLD defines educat7 2 as primary incomplete, and S2AQ4 "
                             "gives the grade that the person completed."),
                "moves": [[2, 3]], "people": "aged 25+", "weight": "the approved weight",
                "rows": [
                    {"key": "less_than_primary", "label": "less than primary",
                     "codes": "1-2", "ours": 32.1, "approach": 20.6, "ilostat": 20.6,
                     "gap_now": 11.5, "gap_after": 0.0},
                    {"key": "primary", "label": "primary or lower secondary",
                     "codes": "3-4", "ours": 39.9, "approach": 51.4, "ilostat": 51.0,
                     "gap_now": -11.1, "gap_after": 0.4}]}}


class TheBlockTests(unittest.TestCase):
    """Test 4: the block ILO of the card."""

    def attempt(self, record) -> Path:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        root = Path(held.name) / "harmonization" / "variables" / "educat7" / "attempts" / "a1"
        root.mkdir(parents=True)
        (root / review.SECOND_LOOK_FILE).write_text(json.dumps(record), encoding="utf-8")
        return root

    def test_the_card_shows_the_block_of_the_mockup_only_for_a_set_aside(self):
        root = self.attempt(mock_record())
        screen = Screen()
        review._block(screen, "ILO", ilo_approach.card_lines(screen, root, PROPOSAL))
        # (W) The block equals the mockup, and no line passes the card width.
        # The literal holds no space at the end of a line.
        self.assertEqual(MOCKUP.split("\n"), [line.rstrip() for line in screen.out])
        self.assertTrue(all(len(line) <= review.LINE_LIMIT for line in screen.out))
        # (W) The NOTES line of the kept card names the block.
        self.assertTrue(str(review.second_look_lines(root)[0]).endswith(
            "; the ILO approach is set aside (block ILO)"))
        # (C) After a pick, the patch changes nothing, so the block goes.
        picked = copy.deepcopy(PROPOSAL)
        picked["construction"]["map"][1]["to"] = 3
        picked["limitations"].append({"issue": "the note of the talk"})
        self.assertEqual([], ilo_approach.card_lines(screen, root, picked))
        # (C) A changed card has no block.
        changed = self.attempt(mock_record("changed"))
        self.assertEqual([], ilo_approach.card_lines(screen, changed, PROPOSAL))
        # (W) A long text wraps and keeps every word.
        record = mock_record()
        record["ilo_approach"]["not_used"] = "word " * 60
        record["ilo_approach"]["rows"][0]["label"] = "a label " * 6
        lines = ilo_approach.card_lines(screen, self.attempt(record), PROPOSAL)
        self.assertTrue(all(len(line) <= review.TABLE_TEXT_WIDTH for line in lines), lines)
        self.assertEqual(60, " ".join(lines).count("word"))
        self.assertEqual(6, " ".join(lines).count("a label"))


if __name__ == "__main__":
    unittest.main()
