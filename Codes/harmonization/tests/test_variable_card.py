"""Tests for the variable card: the duty tables and the renderer.

The golden texts of the three approved screens are copied, letter for
letter, from design note section 7.1, "Environment Prepping/
harmonization_block_design.md". One test re-reads the note and proves
the copies still match it. The marital golden reproduces the note's
supplementary snippets, the "rejected:" line and the MAP table's full
form, on the renderer's own SOURCE anchor; its MAP and CHECKER lines
are proved against the note's own snippets, letter for letter. Every
number is the note's invented number.
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402
import classification  # noqa: E402

NOTE_PATH = (HERE.parent.parent.parent / "Environment Prepping"
             / "harmonization_block_design.md")

# The three approved screens of note section 7.1, letter for
# letter. Every number in them is the note's invented number.
GOLDEN_AGE = """\
-- demography 2 of 9: age -------------------------[ A ]--[card 2]--

  WHAT       Individual age  (GLD: integer, years)

  SOURCE     variable   in    question                          page
             --------   --    ------------------------------   ----
             B4_q5      D1    B4 q5  "Age in completed years"     12

  UNIVERSE   all household members

  LOGIC      gen age = B4_q5
             replace age = 98 if age > 98 & age != .

  NUMBERS    n 596,686   missing 214 (0.0%)   min 0  max 98   Stata agrees

  CHECKER    ok

  [a]pprove     [s]pawn agent with a note     [k]skip
"""[:-1]

GOLDEN_OCCUP = """\
-- labor 12 of 31: occup_isco --------------[ A + lookup ]--[card 38]--

  WHAT       Occupation, ISCO-88  (GLD: 4-digit code)

  SOURCE     variable   in    question                          page
             --------   --    ------------------------------   ----
             B51_q6     D3    B5.1 q6 "Occupation (NCO-68)"       28
             nco_68     D14   (crosswalk: India_occup_corr...)     -

  LOGIC      merge m:1 nco_68 using "`path_in_stata'/India_occup..."
             gen occup_isco = isco_88

  MAP        (300 codes; the 15 biggest shown; 285 more in the card file)

  NUMBERS    n 227,802   missing 1,204 (0.5%)   Stata agrees

  TRANSFORM  lookup: NCO-68 -> ISCO-88 through India_occup_correspondences.dta
             unmatched: 3 codes, 412 rows -> missing   [listed in the card]

  CHECKER    ok

  [a]pprove     [s]pawn agent with a note     [k]skip
"""[:-1]

GOLDEN_WAGE = """\
-- labor 19 of 31: wage --------------[ B2 + imputation ]--[card 45]--

  WHAT       Wage, main job  (GLD: continuous, local currency)

  SOURCE     variable   in    question                          page
             --------   --    ------------------------------   ----
             wage_band  D3    B5.3 q15 "Weekly wage bracket"      31
             (none)     -     components asked, not captured       -

  UNIVERSE   employed wage workers  (uses lstatus, card 33)

  LOGIC      gen wage = 60  if wage_band == 1    // bracket 20-100
             gen wage = ...

  MAP        12 brackets -> midpoints  [full table in the card file]

  NUMBERS    n 84,310   missing 2,101 (2.4%)   Stata agrees
             mean under lower bound 1,050 | midpoint 1,240 | upper 1,430

  TRANSFORM  imputation: bracket midpoint; top bracket = 1.5 x its
             lower bound (4.1% of earners sit there)
             note: NSO bands only; the exact wage was never captured (B2)

  CHECKER    ok

  [a]pprove (this accepts the stated assumption)   [s]pawn   [k]skip
"""[:-1]

# The marital card: the note's supplementary snippets (the
# rejected line, the MAP full form) on the renderer's SOURCE
# anchor. The MAP and CHECKER lines are proved against the
# note's snippets in the tests below.
GOLDEN_MARITAL = """\
-- demography 3 of 9: marital ---------------------[ A ]--[card 3]--

  WHAT       Marital status  (GLD: 5 categories)

  SOURCE     variable   in    question                          page
             --------   --    ------------------------------   ----
             B4_q6      D1    B4 q6  "Current marital status?"    12

             rejected: B4_q9 (refers to the spouse)

  UNIVERSE   all household members

  LOGIC      gen marital = .

  MAP        raw   raw label            ->   gld   gld label          rows
             ---   ------------------        ---   --------------  -------
             1     never married             1     Never married    301,422
             2     currently married         2     Married          260,050
             9     not recorded              .     (missing)            214

  NUMBERS    n 561,472   missing 214 (0.0%)   Stata agrees

  CHECKER    ok

  [a]pprove     [s]pawn agent with a note     [k]skip
"""[:-1]


def note_blocks() -> list[str]:
    """The code blocks of note section 7.1, straight from the note."""
    text = NOTE_PATH.read_text(encoding="utf-8")
    section = text[text.index("### 7.1"): text.index("## 8.")]
    parts = section.split("```")
    return [parts[i].strip("\n") for i in range(1, len(parts), 2)]


class TestGoldenScreens(unittest.TestCase):
    """The renderer must match the approved screens line for line."""

    def test_age_screen(self):
        drawn = card_mod.render_card(fx.age_card(), {}, fx.AGE_PLACE)
        self.assertEqual(drawn, GOLDEN_AGE)

    def test_occup_screen(self):
        drawn = card_mod.render_card(fx.occup_card(), {}, fx.OCCUP_PLACE)
        self.assertEqual(drawn, GOLDEN_OCCUP)

    def test_wage_screen(self):
        drawn = card_mod.render_card(fx.wage_card(), {}, fx.WAGE_PLACE)
        self.assertEqual(drawn, GOLDEN_WAGE)

    def test_the_goldens_are_the_note_screens(self):
        """The three copies in this file still match the note itself."""
        blocks = note_blocks()
        self.assertEqual(GOLDEN_AGE, blocks[0])
        self.assertEqual(GOLDEN_OCCUP, blocks[1])
        self.assertEqual(GOLDEN_WAGE, blocks[2])

    def test_marital_screen(self):
        drawn = card_mod.render_card(fx.marital_card(), {},
                                     fx.MARITAL_PLACE)
        self.assertEqual(drawn, GOLDEN_MARITAL)

    def test_marital_map_and_rejected_line_match_the_note(self):
        """The MAP full form and the rejected line, letter for letter
        against the note's own snippet (block 4 of section 7.1)."""
        snippet = note_blocks()[3]
        drawn = card_mod.render_card(fx.marital_card(), {},
                                     fx.MARITAL_PLACE)
        lines = snippet.split("\n")
        start = next(number for number, line in enumerate(lines)
                     if line.strip().startswith("MAP"))
        map_lines = [line for line in lines[start:] if line.strip()]
        for line in map_lines:
            self.assertIn(line, drawn.split("\n"))
        rejected = next(line for line in snippet.split("\n")
                        if "rejected:" in line)
        self.assertIn(rejected, drawn.split("\n"))
        at = drawn.split("\n")
        self.assertEqual(at[at.index(rejected) - 1], "",
                         "one empty line sits before the rejected line")

    def test_checker_flag_matches_the_note(self):
        """The FLAG rendering, letter for letter against the note's
        own snippet (block 5 of section 7.1)."""
        snippet = note_blocks()[4]
        card = fx.marital_card()
        card["checker"] = {"verdict": "flag", "flags": [
            {"kind": "universe",
             "text": "3,120 persons aged 0-9 are married",
             "suggestion": "add the age >= 10 universe, as 1994 did"}]}
        drawn = card_mod.render_card(card, {}, fx.MARITAL_PLACE)
        for line in snippet.split("\n"):
            self.assertIn(line, drawn.split("\n"))

    def test_unmapped_observed_code(self):
        """An observed raw code the map does not handle renders as
        '?? unmapped' with its count."""
        parts = fx.marital_parts()
        parts["numbers"]["engine"]["by_category"]["7"] = 1204
        drawn = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.MARITAL_PLACE)
        line = next(l for l in drawn.split("\n") if "?? unmapped" in l)
        self.assertIn("7", line)
        self.assertTrue(line.endswith("1,204"))

    def test_map_truncates_over_15_rows(self):
        """A MAP over 15 rows shows the 15 biggest plus the count
        line; the smallest rows stay in the card file."""
        parts = fx.marital_parts()
        parts["logic"]["response_map"] = [
            {"raw": str(code), "raw_label": f"answer {code}",
             "gld": code, "gld_label": f"category {code}"}
            for code in range(1, 19)]
        parts["numbers"]["engine"]["by_category"] = {
            str(code): 1000 * (19 - code) for code in range(1, 19)}
        drawn = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.MARITAL_PLACE)
        lines = drawn.split("\n")
        self.assertIn(" " * 13 + "(3 more rows in the card file, all mapped)",
                      lines)
        self.assertTrue(any("answer 1 " in line for line in lines))
        self.assertFalse(any("answer 18" in line for line in lines),
                         "the smallest row stays in the card file")
        shown = [line for line in lines if "answer " in line]
        self.assertEqual(len(shown), 15)

    def test_an_unmapped_row_survives_any_truncation(self):
        """The exceptions are protected: with 30 mapped rows and one
        small unmapped one, the unmapped row still shows, and the
        count line does not claim "all mapped" falsely (the hidden
        rows really are all mapped)."""
        parts = fx.marital_parts()
        parts["logic"]["response_map"] = [
            {"raw": str(code), "raw_label": f"answer {code}",
             "gld": code, "gld_label": f"category {code}"}
            for code in range(1, 31)]
        counts = {str(code): 1000 * (31 - code) for code in range(1, 31)}
        counts["77"] = 3
        parts["numbers"]["engine"]["by_category"] = counts
        drawn = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.MARITAL_PLACE)
        lines = drawn.split("\n")
        held = next(line for line in lines if "?? unmapped" in line)
        self.assertTrue(held.endswith("3"),
                        "the smallest row shows because it is unmapped")
        self.assertIn(" " * 13 + "(16 more rows in the card file, "
                      "all mapped)", lines)

    def test_a_missing_code_row_survives_any_truncation(self):
        """A mapped row whose raw code is a missing token always
        shows, however small its count."""
        parts = fx.marital_parts()
        parts["logic"]["response_map"] = [
            {"raw": str(code), "raw_label": f"answer {code}",
             "gld": code, "gld_label": f"category {code}"}
            for code in range(1, 31)] + [
            {"raw": "99", "raw_label": "not recorded", "gld": ".",
             "gld_label": "(missing)"}]
        counts = {str(code): 1000 * (31 - code) for code in range(1, 31)}
        counts["99"] = 2
        parts["numbers"]["engine"]["by_category"] = counts
        parts["logic"]["missing_tokens"] = ["99"]
        drawn = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.MARITAL_PLACE)
        lines = drawn.split("\n")
        self.assertTrue(any("not recorded" in line for line in lines),
                        "the missing-code row shows")
        self.assertIn(" " * 13 + "(16 more rows in the card file, "
                      "all mapped)", lines)

    def test_all_mapped_appears_only_when_true(self):
        """Under the cap nothing is hidden, so no count line and no
        "all mapped" claim prints at all."""
        drawn = card_mod.render_card(fx.marital_card(), {},
                                     fx.MARITAL_PLACE)
        self.assertNotIn("all mapped", drawn)
        self.assertNotIn("more rows in the card file", drawn)

    def test_logic_is_never_truncated(self):
        """A forty-line LOGIC block prints all forty lines (the
        owner, 2026-09-23: no line truncation in LOGIC)."""
        parts = fx.age_parts()
        block = "\n".join(f"replace age = {n} if B4_q5 == {n}"
                           for n in range(1, 41))
        parts["logic"]["stata_block"] = block
        parts["checker"] = {"verdict": "ok", "flags": []}
        drawn = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.AGE_PLACE)
        lines = drawn.split("\n")
        shown = [line for line in lines if "replace age = " in line]
        self.assertEqual(len(shown), 40)
        self.assertIn(" " * 13 + "replace age = 40 if B4_q5 == 40", lines)

    def test_numbers_shows_the_missing_share(self):
        """One decimal, computed as missing over n plus missing."""
        drawn = card_mod.render_card(fx.wage_card(), {}, fx.WAGE_PLACE)
        self.assertIn("missing 2,101 (2.4%)", drawn)
        parts = fx.age_parts()
        parts["numbers"]["engine"].update(n=0, missing=0)
        parts["checker"] = {"verdict": "ok", "flags": []}
        empty = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.AGE_PLACE)
        self.assertNotIn("%", empty.split("CHECKER")[0].split("NUMBERS")[1],
                         "no share prints when n plus missing is zero")

    def test_universe_names_dependencies_by_exception(self):
        """A non-empty depends_on adds the tail with the card number
        when the place maps one, and the bare name otherwise. An
        empty depends_on adds nothing."""
        drawn = card_mod.render_card(fx.wage_card(), {}, fx.WAGE_PLACE)
        self.assertIn("  UNIVERSE   employed wage workers  "
                      "(uses lstatus, card 33)", drawn.split("\n"))
        place = {key: value for key, value in fx.WAGE_PLACE.items()
                 if key != "cards"}
        bare = card_mod.render_card(fx.wage_card(), {}, place)
        self.assertIn("  UNIVERSE   employed wage workers  "
                      "(uses lstatus)", bare.split("\n"))
        plain = card_mod.render_card(fx.age_card(), {}, fx.AGE_PLACE)
        self.assertIn("  UNIVERSE   all household members",
                      plain.split("\n"))
        self.assertNotIn("(uses", plain)

    def test_the_flag_key_variant_and_its_precedence(self):
        """A flag verdict renders the third key row; on a card with
        both an imputation and an open flag, the flag wording wins."""
        card = fx.marital_card()
        card["checker"] = {"verdict": "flag", "flags": [
            {"kind": "universe", "text": "an open objection"}]}
        drawn = card_mod.render_card(card, {}, fx.MARITAL_PLACE)
        self.assertTrue(drawn.endswith(card_mod.KEY_ROW_FLAG))
        both = fx.wage_card()
        both["checker"] = {"verdict": "flag", "flags": [
            {"kind": "transform", "text": "an open objection"}]}
        held = card_mod.render_card(both, {}, fx.WAGE_PLACE)
        self.assertTrue(held.endswith(card_mod.KEY_ROW_FLAG))
        self.assertNotIn(card_mod.KEY_ROW_IMPUTATION, held)

    def test_the_flag_key_row_matches_the_note(self):
        """The third variant, letter for letter against the note's
        own snippet (block 6 of section 7.1)."""
        self.assertEqual(note_blocks()[5], card_mod.KEY_ROW_FLAG)

    def test_report_by_exception(self):
        """An empty universe, a null benchmark and an empty transform
        list print nothing."""
        drawn = card_mod.render_card(fx.occup_card(), {}, fx.OCCUP_PLACE)
        self.assertNotIn("UNIVERSE", drawn)
        self.assertNotIn("benchmark", drawn)
        aged = card_mod.render_card(fx.age_card(), {}, fx.AGE_PLACE)
        self.assertNotIn("TRANSFORM", aged)
        self.assertNotIn("prior year", aged)

    def test_not_asked_row_for_a_derived_source(self):
        """A data row with no question and no note reads
        '(not asked: NSO-derived)' in the question column."""
        card = valid_case_card("E")
        drawn = card_mod.render_card(
            card, {}, {"section": "sampling", "n": 1, "of": 3, "card": 1})
        self.assertIn("(not asked: NSO-derived)", drawn)

    def test_legend_maps_a_dataset_to_its_handle(self):
        parts = fx.age_parts()
        parts["mapping"]["sources"][0]["dataset"] = "persons.dta"
        parts["checker"] = {"verdict": "ok", "flags": []}
        drawn = card_mod.render_card(card_mod.build_card(**parts),
                                     {"persons.dta": "D1"}, fx.AGE_PLACE)
        self.assertEqual(drawn, GOLDEN_AGE)

    def test_agent_notes_label_keeps_one_space_before_its_content(self):
        """The 11-character AGENT NOTES label fills the label field, so
        the renderer adds one separating space. The golden line pins
        the spacing."""
        parts = fx.age_parts()
        parts["agent_flags"] = [{"about": "universe",
                                 "reason": "Verify the age universe."}]
        parts["checker"] = {"verdict": "ok", "flags": []}
        drawn = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.AGE_PLACE)
        lines = drawn.split("\n")
        self.assertIn("  AGENT NOTES universe: Verify the age universe.",
                      lines)
        self.assertNotIn("  AGENT NOTESuniverse: Verify the age universe.",
                         lines)

    def test_imputation_key_row_only_with_an_imputation(self):
        self.assertTrue(GOLDEN_WAGE.endswith(card_mod.KEY_ROW_IMPUTATION))
        self.assertTrue(GOLDEN_AGE.endswith(card_mod.KEY_ROW))
        self.assertTrue(GOLDEN_OCCUP.endswith(card_mod.KEY_ROW))


# ---------------------------------------------------------------------------
# the duty tables
# ---------------------------------------------------------------------------


def valid_case_card(case: str) -> dict:
    """One complete, passing card per source case."""
    parts = fx.age_parts()
    parts["case"] = case
    if case == "B1":
        parts["variable"] = "employed"
        parts["case_evidence"] = {"comparison": {
            "provided": "employed", "rebuilt_from": ["B51_q3", "B51_q4"],
            "agreement_share": 0.984,
            "who_differs": "unpaid family workers", "choice": "rebuilt",
            "why": "GLD follows ICLS; the NSO definition excludes unpaid "
                   "family work"}}
    elif case == "B2":
        parts["case_evidence"] = {"comparison": {
            "provided": "employed", "rebuilt_from": [],
            "choice": "provided",
            "why": "components not captured; the GLD definition cannot "
                   "be applied"}}
    elif case == "C":
        parts["case_evidence"] = {"construction": {
            "order": ["employment first", "then unemployment",
                      "then OLF"],
            "rule": "ICLS-13 priority order",
            "components_missing_handling": "a person with every "
            "component missing stays missing"}}
    elif case == "D":
        parts["case_evidence"] = {"not_captured": {
            "searched": ["D1", "D2"],
            "note": "no variable in any dataset matches"}}
    elif case == "E":
        parts["case_evidence"] = {"derived": {
            "accepted_because": "sampling design variable; the design "
            "documents describe it", "document": "none found"}}
        parts["mapping"]["sources"] = [
            {"variable": "wgt", "dataset": "D1", "question": None,
             "note": ""}]
    elif case == "F":
        parts["case_evidence"] = {"absent": {
            "index_searched": True,
            "candidates_rejected": [{"id": "B4_q9",
                                     "why": "refers to the spouse"}]}}
    elif case == "I":
        parts["case_evidence"] = {"twins": {
            "candidates": [
                {"variable": "B3_q2", "dataset": "D1", "n": 555000,
                 "missing": 6900},
                {"variable": "B4_q6", "dataset": "D1", "n": 561472,
                 "missing": 214}],
            "disagreement_share": 0.021, "winner": "B4_q6",
            "why": "asked of the person, not the head; fewer missing"}}
    return card_mod.build_card(**parts)


class TestDutyTables(unittest.TestCase):
    def test_nine_source_rows_and_three_transform_rows(self):
        self.assertEqual(len(card_mod.SOURCE_REQUIREMENTS), 9)
        self.assertEqual([row["case"]
                          for row in card_mod.SOURCE_REQUIREMENTS],
                         list(classification.CASES))
        self.assertEqual([row["type"]
                          for row in card_mod.TRANSFORM_REQUIREMENTS],
                         list(classification.TRANSFORM_TYPES))

    def test_a_complete_card_passes_for_every_case(self):
        for case in classification.CASES:
            card = valid_case_card(case)
            self.assertEqual(card["case"], case)

    def test_b1_without_the_comparison_refuses_with_the_duty_named(self):
        parts = fx.age_parts()
        parts["case"] = "B1"
        with self.assertRaises(ValueError) as caught:
            card_mod.build_card(**parts)
        self.assertIn("the case B1 card owes the provided-versus-rebuilt "
                      "comparison", str(caught.exception))

    def test_each_owing_case_refuses_without_its_evidence(self):
        duties = {row["case"]: row for row in card_mod.SOURCE_REQUIREMENTS}
        for case in ("B2", "C", "D", "E", "F", "I"):
            card = valid_case_card(case)
            card["case_evidence"] = {}
            with self.assertRaises(ValueError) as caught:
                card_mod.check_card(card)
            self.assertIn(duties[case]["duty"], str(caught.exception))

    def test_a_and_h_owe_nothing_extra(self):
        for case in ("A", "H"):
            card = valid_case_card(case)
            card["case_evidence"] = {}
            card_mod.check_card(card)

    def test_a_lookup_without_the_unmatched_counts_refuses(self):
        parts = fx.occup_parts()
        del parts["transforms"][0]["detail"]["unmatched"]
        with self.assertRaises(ValueError) as caught:
            card_mod.build_card(**parts)
        self.assertIn("the crosswalk file and the unmatched counts",
                      str(caught.exception))
        self.assertIn("missing unmatched", str(caught.exception))

    def test_an_imputation_without_the_sensitivity_refuses(self):
        parts = fx.wage_parts()
        del parts["transforms"][0]["detail"]["sensitivity"]
        with self.assertRaises(ValueError) as caught:
            card_mod.build_card(**parts)
        self.assertIn("the assumption sentence, the three-point "
                      "sensitivity and the top-bracket rule",
                      str(caught.exception))

    def test_an_arithmetic_without_the_formula_refuses(self):
        parts = fx.age_parts()
        parts["transforms"] = [{"type": "arithmetic", "detail": {}}]
        with self.assertRaises(ValueError) as caught:
            card_mod.build_card(**parts)
        self.assertIn("owes the formula", str(caught.exception))

    def test_complete_transforms_pass(self):
        fx.occup_card()
        fx.wage_card()

    def test_valid_pairs_hold_both_ways(self):
        for case in ("D", "F", "H"):
            self.assertFalse(classification.VALID_PAIRS[case])
            card = valid_case_card(case)
            card["transforms"] = [{"type": "arithmetic",
                                   "detail": {"formula": "x / 12"}}]
            with self.assertRaises(ValueError) as caught:
                card_mod.check_card(card)
            self.assertIn(f"the case {case} never carries a transform",
                          str(caught.exception))
            valid_case_card(case)
        for case in ("A", "B1", "B2", "C", "E", "I"):
            self.assertTrue(classification.VALID_PAIRS[case])
        fx.occup_card()

    def test_a_merge_without_a_lookup_transform_refuses(self):
        parts = fx.occup_parts()
        parts["transforms"] = []
        del parts["logic"]["map_note"]
        with self.assertRaises(ValueError) as caught:
            card_mod.build_card(**parts)
        self.assertIn("carries no lookup", str(caught.exception))


class TestBuildCard(unittest.TestCase):
    def test_display_case_is_written_by_the_fixed_function(self):
        self.assertEqual(fx.wage_card()["display_case"],
                         "B2 + imputation")
        self.assertEqual(fx.occup_card()["display_case"], "A + lookup")
        self.assertEqual(fx.age_card()["display_case"], "A")

    def test_display_case_names_the_component(self):
        parts = fx.wage_parts()
        parts["transforms"][0]["component"] = "brackets"
        card = card_mod.build_card(**parts)
        self.assertEqual(card["display_case"], "B2 + imputation(brackets)")

    def test_a_card_that_breaks_the_schema_refuses(self):
        parts = fx.age_parts()
        parts["case"] = "G"
        with self.assertRaises(ValueError) as caught:
            card_mod.build_card(**parts)
        self.assertIn("variable-card.schema.json", str(caught.exception))

    def test_an_unknown_transform_type_refuses(self):
        parts = fx.age_parts()
        parts["transforms"] = [{"type": "translation", "detail": {}}]
        with self.assertRaises(ValueError):
            card_mod.build_card(**parts)

    def test_the_built_card_carries_the_core_members(self):
        card = fx.age_card()
        for member in ("survey", "section", "variable", "definition",
                       "case", "transforms", "display_case", "mapping",
                       "case_evidence", "logic", "numbers", "checker",
                       "review"):
            self.assertIn(member, card)
        self.assertEqual(card["review"]["state"], "pending")
        self.assertEqual(card["checker"]["verdict"], "ok")

    def test_check_card_leaves_the_card_unchanged(self):
        card = fx.wage_card()
        before = copy.deepcopy(card)
        card_mod.check_card(card)
        self.assertEqual(card, before)

    def test_unchecked_card_retains_agent_warnings_without_claiming_review(self):
        warning = {"about": "reference period",
                   "reason": "Questionnaire says monthly; raw label says weekly."}
        card = card_mod.build_card(**fx.age_parts(), agent_flags=[warning])
        self.assertEqual({"verdict": "not_run", "flags": []}, card["checker"])
        self.assertEqual([warning], card["agent_flags"])
        drawn = card_mod.render_card(card, {}, fx.AGE_PLACE)
        self.assertIn("AGENT NOTES", drawn)
        self.assertIn(warning["reason"], drawn)
        # CHANGED (2026-09-25): the owner's mock words for a checker
        # that did not run. The old text was "Review has not run".
        self.assertIn("  CHECKER    not run in this version", drawn)
        self.assertNotIn("CHECKER    ok", drawn)



# ---------------------------------------------------------------------------
# the owner's rulings of 2026-09-25 (the mock of the redesigned run)
# ---------------------------------------------------------------------------

# The note of the GEO 2024 pid card, word for word from the saved card,
# and the lines the mock shows for it (screen 7).
PID_NOTE = {"about": "format",
            "reason": ("the GLD page types pid as a string; the engine "
                       "subset has no string concatenation, so the card "
                       "stores the number UID*100 + MemberNo and the "
                       "template pass can format it as a string")}
PID_LINES = [
    "  AGENT NOTES format: the GLD page types pid as a string; the Stata "
    "commands that a card may use",
    "              have no string concatenation, so the card stores the "
    "number UID*100 + MemberNo and the",
    "              template step can format it as a string"]


def drawn_with(**changes) -> str:
    parts = fx.age_parts()
    parts.update(changes)
    parts.setdefault("checker", {"verdict": "ok", "flags": []})
    return card_mod.render_card(card_mod.build_card(**parts), {},
                                fx.AGE_PLACE)


class TestTheWordMap(unittest.TestCase):
    """Decision 10 of the mock: the screen replaces the internal
    phrases of a model note; the card file keeps the model's words."""

    def test_the_pid_note_reads_as_the_mock(self):
        drawn = drawn_with(agent_flags=[PID_NOTE])
        lines = drawn.split("\n")
        start = lines.index(PID_LINES[0])
        self.assertEqual(lines[start:start + 3], PID_LINES)

    def test_the_card_file_keeps_the_model_words(self):
        parts = fx.age_parts()
        card = card_mod.build_card(checker={"verdict": "ok", "flags": []},
                                   agent_flags=[PID_NOTE], **parts)
        before = copy.deepcopy(card)
        card_mod.render_card(card, {}, fx.AGE_PLACE)
        self.assertEqual(card, before)
        self.assertIn("engine subset", card["agent_flags"][0]["reason"])

    def test_the_phrases_of_the_geo_notes(self):
        note = [{"about": "candidates entry",
                 "reason": "the candidates file names Status as provided"},
                {"about": "universe filter",
                 "reason": "its column is not in the session frame"},
                {"about": "candidates",
                 "reason": "The candidates entry marks it not_found"}]
        drawn = drawn_with(agent_flags=note)
        self.assertIn("source list: the source list names Status as "
                      "provided", drawn)
        self.assertIn("universe filter: its column is not in the data the "
                      "agent reads", drawn)
        # A phrase at the start of a sentence keeps its capital letter,
        # and a whole label changes as one word.
        self.assertIn("source list: The source list marks it not_found",
                      drawn)

    def test_a_general_word_keeps_its_normal_sense(self):
        note = [{"about": "Status code 4",
                 "reason": "the apprentice rows map to paid employee; a "
                           "request for the page is in the notes"}]
        drawn = drawn_with(agent_flags=note)
        self.assertIn("map to paid employee; a request for the page", drawn)

    def test_a_word_inside_a_longer_name_stays(self):
        self.assertEqual(card_mod.plain_words("my_session frame_x"),
                         "my_session frame_x")
        self.assertEqual(card_mod.plain_words("the wb_gateway answered"),
                         "the World Bank gateway answered")

    def test_a_source_row_note_uses_the_word_map(self):
        parts = fx.age_parts()
        parts["mapping"]["sources"].append(
            {"variable": "x", "dataset": "D1", "question": None,
             "note": "named by the candidates file"})
        drawn = drawn_with(mapping=parts["mapping"])
        self.assertIn("named by the source list", drawn)


class TestTheProseLayout(unittest.TestCase):
    def test_a_long_note_wraps_under_its_label(self):
        drawn = drawn_with(agent_flags=[PID_NOTE])
        for line in drawn.split("\n"):
            self.assertLessEqual(len(line), card_mod.NOTE_WIDTH)

    def test_a_long_word_is_never_cut(self):
        word = "Special_Status_1_to_Special_Status_3_and_the_rest" * 2
        drawn = drawn_with(agent_flags=[{"about": "source", "reason": word}])
        self.assertIn(word, drawn)

    def test_each_rejected_source_starts_its_own_line(self):
        parts = fx.age_parts()
        parts["mapping"]["alternatives_rejected"] = [
            {"id": "H1_Self_estimation_of_status",
             "why": "self-perceived group membership is not the job-based "
                    "status"},
            {"id": "Hired", "why": "a derived two-way flag; it cannot give "
                                   "the five GLD categories"}]
        lines = drawn_with(mapping=parts["mapping"]).split("\n")
        start = next(i for i, line in enumerate(lines)
                     if "rejected:" in line)
        self.assertEqual(lines[start:start + 3], [
            "             rejected: H1_Self_estimation_of_status "
            "(self-perceived group membership is not the",
            "                       job-based status)",
            "                       Hired (a derived two-way flag; it cannot "
            "give the five GLD categories)"])


class TestTheCheckerLine(unittest.TestCase):
    """Decision 5 of the mock: one CHECKER line for the benchmark
    flags. The card file keeps one flag for each breached row."""

    FLAGS = [{"kind": "benchmark",
              "text": "share paid employee: ours 68.5 vs ILOSTAT 52.7, "
                      "band 1.5"},
             {"kind": "benchmark",
              "text": "share self-employed: ours 22.3 vs ILOSTAT 17.2, "
                      "band 1.5"}]

    def test_the_benchmark_flags_print_as_one_line(self):
        drawn = drawn_with(checker={"verdict": "flag", "flags": self.FLAGS})
        self.assertIn("  CHECKER    FLAG (benchmark): 2 rates are more than "
                      "1.5 points from the benchmark. See BENCHMARK.",
                      drawn.split("\n"))
        self.assertEqual(drawn.count("FLAG ("), 1)
        self.assertTrue(drawn.endswith(card_mod.KEY_ROW_FLAG))

    def test_one_rate_and_a_band_that_no_text_states(self):
        flag = {"kind": "benchmark", "text": "share employer: ours 3.2"}
        drawn = drawn_with(checker={"verdict": "flag", "flags": [flag]})
        self.assertIn("FLAG (benchmark): 1 rate is outside the band of the "
                      "benchmark. See BENCHMARK.", drawn)

    def test_another_flag_keeps_its_own_line(self):
        other = {"kind": "universe", "text": "3 persons aged 0-9 work",
                 "suggestion": "add the age >= 10 universe"}
        drawn = drawn_with(checker={"verdict": "flag",
                                    "flags": [other, *self.FLAGS]})
        lines = drawn.split("\n")
        at = lines.index("  CHECKER    FLAG (universe): 3 persons aged 0-9 "
                         "work")
        self.assertEqual(lines[at + 1],
                         "             suggestion: add the age >= 10 "
                         "universe")
        self.assertEqual(lines[at + 2],
                         "             FLAG (benchmark): 2 rates are more "
                         "than 1.5 points from the benchmark. See "
                         "BENCHMARK.")

    def test_a_checker_that_did_not_run(self):
        drawn = drawn_with(checker={"verdict": "not_run", "flags": []})
        self.assertIn("  CHECKER    not run in this version",
                      drawn.split("\n"))


if __name__ == "__main__":
    unittest.main()
