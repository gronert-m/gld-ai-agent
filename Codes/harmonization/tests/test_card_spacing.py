"""The white space of the cards (2026-11-04, card spacing).

Added (2026-11-04, card spacing). Owner, 2026-11-04: "Need more white space
in that card. Its all packed text." The lead proposed five rules in a
mockup, and the owner said yes on 2026-11-04 to what the mockup shows:

1. A blank line comes after the rule of each block.
2. Prose wraps at 72 columns (proposal_review.PROSE_WIDTH). Tables and
   lines of code keep their width.
3. A blank line separates the groups inside WHAT and LOGIC.
4. In the PANEL block of the keys card, the counts and the shares stand in
   their own right-aligned columns.
5. The override question gets blank lines after its head, between the rules
   and around the lines of the answer.

The tests pin each rule in both directions. The last tests render one card
of each kind and compare its words with the words of the same card of
release 0.1.0-rc23 (golden/card-spacing-rc23-words.json): only the blank
lines and the wrap points may differ. The one other difference is a share
of PANEL, which lost its brackets by rule 4.

CHANGED (2026-11-04, merge with the benchmark weights): the golden file
holds the words of rc23 with the benchmark weights change, the code before
the card spacing. That change adds one line to the urban card of the GEO
cards: "These shares count rows. No approved weight exists yet." The other
five cards have the words of rc23. The golden file was made again once with
the same render functions on an export of rc23 with the weights change. The
same script gives the old golden file on an export of rc23. Owner,
2026-11-04: "Yes please do the weights fix adn the spacing".

The cards are the invented cards of other test modules, by module import.
Every label, value and count is invented. No model call and no network call
happen.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import code_built  # noqa: E402
import code_cards  # noqa: E402
import override_rules  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import section_run  # noqa: E402

GOLDEN = HERE / "golden" / "card-spacing-rc23-words.json"
PLAIN_RULE = "-" * review.BLOCK_RULE_WIDTH
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
# A line of a card block or of the question: a label in the label column,
# or an indent, then its text. A status line ("ok    ...") is not one.
BLOCK_LINE = re.compile(r"^([A-Z]{3,10} +| +)\S")
# An invented text of prose.
PROSE = ("The invented survey asks each person one question about the work of "
         "the last seven days, and the answer gives the code of the person "
         "in the invented table of this test.")
# The widest line of prose in a block: 72 columns of text and 2 columns for
# a bullet or the indent of a wrapped line.
PROSE_LINE = 72 + 2
# An invented table line of 80 columns with column gaps.
TABLE_LINE = f"{'an invented row label':<40}{'1,234':>20}{'56.7%':>20}"


def say_screen():
    lines: list[str] = []
    return plan_page.Screen(say=lines.append, ask=lambda _prompt: None), lines


def words(lines) -> str:
    """The words of some screen lines: no color, no blank line, and one
    space between two words."""
    return " ".join(ESCAPE.sub("", "\n".join(lines)).split())


def text_of(lines: list[str]) -> list[str]:
    """The text of the block lines after the label column."""
    return [line[review.CARD_LABEL:] for line in lines]


# ---------------------------------------------------------------------------
# Rule 1: a blank line after the rule of each block.
# ---------------------------------------------------------------------------


class TheRuleSpaceTests(unittest.TestCase):

    def test_a_blank_line_follows_the_rule_of_each_block(self):
        for label in ("SOURCE", "LOGIC", "NUMBERS", "NOTES", "PANEL", "COMPARE"):
            with self.subTest(label=label):
                shown, lines = say_screen()
                review._block(shown, label, ["an invented line"])
                self.assertEqual(["", PLAIN_RULE, "",
                                  f"{label:<{review.CARD_LABEL}}an invented line"], lines)

    def test_what_has_no_rule_and_one_blank_line(self):
        # The other direction: the first block keeps one blank line and no
        # rule, as before.
        shown, lines = say_screen()
        review._block(shown, "WHAT", ["an invented line"])
        self.assertEqual(["", "WHAT       an invented line"], lines)


# ---------------------------------------------------------------------------
# Rule 2: prose wraps at 72 columns; tables and code keep their width.
# ---------------------------------------------------------------------------


class TheProseWidthTests(unittest.TestCase):

    def test_the_widths(self):
        self.assertEqual(72, review.PROSE_WIDTH)
        self.assertEqual(review.PROSE_WIDTH + 2, review.BLOCK_TEXT_WIDTH)
        self.assertEqual(review.LINE_LIMIT - review.CARD_LABEL - 2,
                         review.TABLE_TEXT_WIDTH)
        self.assertEqual(review.PROSE_WIDTH, review.LOGIC_WIDTH)
        self.assertEqual(review.BLOCK_TEXT_WIDTH, review.NOTE_WIDTH)
        self.assertEqual(review.PROSE_WIDTH, override_rules.QUESTION_WIDTH)

    def test_fold_wraps_prose_at_72_columns_and_keeps_a_narrower_width(self):
        long = " ".join([PROSE] * 3)
        for width in (review.LINE_LIMIT, 84, 80, 72):
            with self.subTest(width=width):
                lines = review._fold(long, width)
                self.assertTrue(all(len(line) <= 72 for line in lines), lines)
                self.assertGreater(max(len(line) for line in lines), 60)
                self.assertEqual(words([long]), words(lines))
        # The other direction: a narrower width stays.
        lines = review._fold(long, 40)
        self.assertTrue(all(len(line) <= 40 for line in lines), lines)
        self.assertEqual(words([long]), words(lines))

    def test_a_long_line_of_what_wraps_at_the_block_text_width(self):
        long = "An invented label (GLD: " + ", ".join(
            f"{code} invented value {code}" for code in range(1, 12)) + ")"
        shown, lines = say_screen()
        review._block(shown, "WHAT", [long])
        body = text_of(lines[1:])
        self.assertGreater(len(body), 2)
        self.assertTrue(all(len(line) <= PROSE_LINE for line in body), body)
        self.assertEqual(words([long]), words(body))
        self.assertFalse(any(line.rstrip().endswith("...") for line in body))

    def test_a_table_line_keeps_its_width(self):
        self.assertEqual(80, len(TABLE_LINE))
        for label in ("NUMBERS", "LOGIC", "SOURCE", "COMPARE"):
            with self.subTest(label=label):
                shown, lines = say_screen()
                review._block(shown, label, [TABLE_LINE])
                self.assertEqual(f"{label:<{review.CARD_LABEL}}" + TABLE_LINE, lines[-1])

    def test_a_line_wider_than_the_table_width_still_wraps_and_is_not_cut(self):
        # The other direction: a line of more than TABLE_TEXT_WIDTH columns
        # wraps at its words, and no word is lost.
        wide = TABLE_LINE + " and an invented tail of words"
        self.assertGreater(len(wide), review.TABLE_TEXT_WIDTH)
        shown, lines = say_screen()
        review._block(shown, "NUMBERS", [wide])
        body = text_of(lines[3:])
        self.assertEqual(2, len(body))
        self.assertTrue(all(len(line) <= review.TABLE_TEXT_WIDTH for line in body))
        self.assertEqual(words([wide]), words(body))

    def test_a_bullet_of_notes_holds_at_most_72_columns_of_text(self):
        shown, _lines = say_screen()
        notes = ["basis: " + PROSE, PROSE, review.FlagNote(PROSE),
                 review.SET_BY_YOU + PROSE]
        lines = review.notes_lines(shown, notes)
        self.assertTrue(all(len(line) <= PROSE_LINE for line in lines), lines)
        self.assertTrue(any(len(line) > PROSE_LINE - 10 for line in lines))
        # No word is lost: each note holds the whole invented text.
        self.assertEqual(len(notes), words(lines).count(words([PROSE])))

    def test_a_data_condition_keeps_the_width_of_code(self):
        self.assertEqual(review.LINE_LIMIT - review.CARD_LABEL - 4, review.CODE_WIDTH)
        shown, _lines = say_screen()
        condition = "okul_biten == 4 | okul_biten == 5 | okul_biten == 7 | okul_biten == 8"
        lines = review._data_route(shown, "1", "educat7 = 7", [condition], PROSE)
        # The condition is code: one line of 77 columns, as before.
        self.assertIn("      * " + condition, lines)
        # The other direction: the words of the agent above it are prose,
        # so they wrap at 72 columns.
        meaning = [line for line in lines if line.startswith("    ")
                   and not line.lstrip().startswith("*")]
        self.assertGreater(len(meaning), 1)
        self.assertTrue(all(len(line) <= 72 for line in meaning), meaning)

    def test_a_route_and_a_check_line_wrap_at_72_columns(self):
        lines = review._wrap_at(PROSE + " " + PROSE, 4, "1   ")
        self.assertTrue(all(len(line) <= review.PROSE_WIDTH for line in lines), lines)
        shown, _lines = say_screen()
        for line in review.fail_lines(shown, PROSE + " " + PROSE):
            text = line.removeprefix(shown.marks["fail"] + " ").strip()
            self.assertLessEqual(len(text), review.PROSE_WIDTH, line)

    def test_a_long_template_line_wraps_and_a_short_one_stays_whole(self):
        # Added (2026-11-04, card spacing): the template line of
        # labor_age_known for underemployment had 80 columns.
        lines = review.fixed_rule_lines("underemployment")
        self.assertTrue(all(len(line) <= review.PROSE_WIDTH for line in lines), lines)
        self.assertIn("template line: underemployment is blank where age < minlaborage "
                      "and age is known", words(lines))
        # The other direction: a short line stays one line.
        self.assertEqual(["template line: whours is blank where lstatus is not 1"],
                         review.fixed_rule_lines("whours"))


# ---------------------------------------------------------------------------
# Rule 3: a blank line between the groups of WHAT and LOGIC.
# ---------------------------------------------------------------------------


class TheGroupTests(unittest.TestCase):

    def block(self, label, lines):
        shown, shown_lines = say_screen()
        review._block(shown, label, lines)
        start = 1 if label == review.FIRST_BLOCK else 3
        return text_of(shown_lines[start:])

    def test_what_has_a_blank_line_before_the_proposal_line(self):
        for line in ("computed by code", "proposal: partial",
                     "proposal: unknown, computed by code"):
            with self.subTest(line=line):
                self.assertEqual(["An invented label (GLD: text)", "", line],
                                 self.block("WHAT", ["An invented label (GLD: text)", line]))

    def test_logic_has_a_blank_line_before_each_group(self):
        lines = ["hhid = HH", "pid  = HH-LINE", "record key = pid, QTR",
                 "household key = hhid-QTR (for hsize and the head)",
                 'each part padded on the left with 0 to its width, joined with "-"']
        self.assertEqual([*lines[:2], "", *lines[2:4], "", lines[4]],
                         self.block("LOGIC", lines))
        self.assertEqual(['every row in scope gets "1 - North"', "",
                          "basis: an invented basis."],
                         self.block("LOGIC", ['every row in scope gets "1 - North"',
                                              "basis: an invented basis."]))

    def test_no_blank_line_where_no_group_starts(self):
        # The other direction. A wrapped line that starts with "computed by
        # code" and goes on is not the proposal line. Another block gets no
        # group line. The first line and a line after a blank line get no
        # second blank line.
        what = ["An invented label (GLD: 1 one, 2 two),",
                "computed by code from the approved invented parent"]
        self.assertEqual(what, self.block("WHAT", what))
        numbers = ["universe       everyone", "basis: an invented line"]
        self.assertEqual(numbers, self.block("NUMBERS", numbers))
        logic = ["basis: an invented basis.", "", "record key = pid, QTR"]
        self.assertEqual(logic, self.block("LOGIC", logic))


# ---------------------------------------------------------------------------
# Rule 4: the counts and the shares of PANEL stand in columns.
# ---------------------------------------------------------------------------


def panel_info(**changes):
    """The fields of an invented rotation panel record, as panel_fields
    gives them. The counts are invented."""
    rp = code_built.rotation_panel
    info = {"verdict": rp.ROTATION_PANEL, "key_has_time_part": True,
            "time_parts": [{"column": "QTR", "prep_role": "period", "width": 1}],
            "time_columns": ["QTR"], "time_part_in_ids": rp.LEAVE_OUT,
            "record_key": ["pid", "QTR"], "household_grain": ["hhid", "QTR"],
            "hhid_parts": ["HH"], "pid_parts": ["HH", "LINE"],
            "measures": {"periods": 4, "person_keys": 33542,
                         "person_keys_in_more_than_one_period": 24004,
                         "person_share_in_more_than_one_period": 0.7156,
                         "households": 12135,
                         "households_in_more_than_one_period": 8756,
                         "household_share_in_more_than_one_period": 0.7216},
            "flags": []}
    info.update(changes)
    return info


class ThePanelColumnTests(unittest.TestCase):

    def lines(self, info, **options):
        shown, _lines = say_screen()
        return code_cards.panel_lines(shown, info, **options)

    def test_the_counts_and_the_shares_stand_in_right_aligned_columns(self):
        lines = self.lines(panel_info())
        self.assertEqual([
            "The file is a rotation panel. The same household or person key comes",
            "back in a later period.",
            "",
            "periods (QTR)                                          4",
            "person keys in more than one period     24,004 of 33,542    71.6%",
            "households in more than one period       8,756 of 12,135    72.2%",
            "",
            "hhid and pid leave out QTR.",
            "pid and QTR identify one row.",
            "",
            "One hhid in two periods can be another family in the same dwelling. So",
            "code counts hsize and the head of the household in each period."], lines)
        self.assertNotRegex(" ".join(lines), r"\(\d+(\.\d+)?%\)")

    def test_a_long_label_or_count_keeps_the_columns_in_line(self):
        rows = [("periods (an invented long name of a time column)", "4", ""),
                ("person keys in more than one period", "1,234,567 of 98,765,432", "1.3%"),
                ("households in more than one period", "8 of 12", "66.7%")]
        lines = code_cards.panel_rows(rows)
        counts = {line.index(count) + len(count) for line, (_l, count, _s) in zip(lines, rows)}
        self.assertEqual(1, len(counts), lines)
        shares = {len(line) for line, (_l, _c, share) in zip(lines, rows) if share}
        self.assertEqual(1, len(shares), lines)
        self.assertTrue(all(line.startswith(label + "  ")
                            for line, (label, _c, _s) in zip(lines, rows)))

    def test_another_verdict_has_one_paragraph_and_a_blank_line_before_a_flag(self):
        # The other direction: a key with no time part gives its one
        # paragraph, with no count line and no blank line.
        lines = self.lines(panel_info(verdict="invented verdict", flags=[]))
        self.assertNotIn("", lines)
        self.assertEqual("The key has no part with a time role, so hhid and pid are as "
                         "before. The SOURCE block shows the role of each part.",
                         words(lines))
        flagged = self.lines(panel_info(verdict="invented verdict",
                                        flags=["An invented flag of the panel."]))
        self.assertEqual(["", "flag An invented flag of the panel."], flagged[-2:])

    def test_the_keep_answer_shows_the_counts_and_no_line_about_the_keys(self):
        lines = self.lines(panel_info(time_part_in_ids=code_built.rotation_panel.KEEP))
        self.assertEqual("The file is a rotation panel. You kept QTR in hhid and pid.",
                         lines[0])
        self.assertEqual("", lines[1])
        self.assertNotIn("hhid and pid leave out QTR.", lines)


# ---------------------------------------------------------------------------
# Rule 5: the override question.
# ---------------------------------------------------------------------------


RULES = ["The GLD contract of an invented variable does not list a fixed value. "
         "It lists the GLD variable kept from the data, a copy, a recode or a "
         "crosswalk.",
         "The GLD contract of an invented variable asks for a crosswalk when the "
         "crosswalk is available."]


class TheQuestionTests(unittest.TestCase):

    def test_the_lines_of_the_question(self):
        lines = override_rules.question_lines(RULES)
        self.assertEqual([
            "Your change breaks these 2 rules:",
            "",
            "  1. The GLD contract of an invented variable does not list a fixed",
            "     value. It lists the GLD variable kept from the data, a copy, a",
            "     recode or a crosswalk.",
            "",
            "  2. The GLD contract of an invented variable asks for a crosswalk when",
            "     the crosswalk is available.",
            ""], lines)
        self.assertTrue(all(len(line) <= override_rules.QUESTION_WIDTH for line in lines))
        one = override_rules.question_lines(RULES[1:])
        self.assertEqual(["Your change breaks this rule:", ""], one[:2])
        self.assertEqual("", one[-1])

    def ask(self, answer, after):
        shown: list[str] = []

        def ask(prompt):
            shown.append(prompt + answer)
            return answer

        screen = plan_page.Screen(say=shown.append, ask=ask)
        result = card_conversation.override_question(screen, {
            "lines": override_rules.question_lines(RULES[1:]),
            "prompt": override_rules.ask_prompt(1), "after": after})
        return result, shown

    def test_blank_lines_go_around_the_lines_of_the_answer(self):
        after = {"yes": ["You overrode 1 rule. The card shows it as an override, and the "
                         "do-file gets a note.", "An invented second line."]}
        (answer, typed), shown = self.ask("y", after)
        self.assertEqual(("yes", ["y"]), (answer, typed))
        self.assertEqual([
            "",
            "  Your change breaks this rule:",
            "",
            "    1. The GLD contract of an invented variable asks for a crosswalk when",
            "       the crosswalk is available.",
            "",
            override_rules.ask_prompt(1) + "y",
            "",
            "  You overrode 1 rule. The card shows it as an override, and the do-file",
            "  gets a note.",
            "",
            "  An invented second line.",
            ""], shown)

    def test_an_answer_with_no_lines_gets_no_blank_lines(self):
        # The other direction: no line of the answer, so no blank line
        # after the prompt.
        (answer, _typed), shown = self.ask("n", {"yes": ["An invented line."]})
        self.assertEqual("no", answer)
        self.assertEqual(override_rules.ask_prompt(1) + "n", shown[-1])

    def test_the_record_of_the_question_has_no_blank_line(self):
        lines = override_rules.question_lines(RULES)
        self.assertIn("", lines)
        prompt = override_rules.ask_prompt(2)
        record = override_rules.request_record(
            request_id="00000000-0000-4000-8000-000000000001", card={
                "survey_id": "TST_2024_LFS", "variable": "industrycat_isic",
                "attempt_id": "invented-attempt", "place": override_rules.PLACE},
            message_number=1,
            faults=[{"rule_id": "invented_rule_one", "pointers": []},
                    {"rule_id": "invented_rule_two", "pointers": []}],
            texts=RULES, notes=["an invented note", "another invented note"],
            question=[*lines, prompt], held_sha256="a" * 64)
        self.assertEqual([line for line in lines if line] + [prompt], record["question"])
        self.assertNotIn("", record["question"])
        self.assertEqual([], override_rules.validate_record(record))


# ---------------------------------------------------------------------------
# The words of each kind of card are the words of release 0.1.0-rc23.
# ---------------------------------------------------------------------------


def _run_case(case_class, method, body):
    case = case_class(method)
    case.setUp()
    try:
        return body(case)
    finally:
        case.doCleanups()
        tear = getattr(case, "tearDown", None)
        if tear is not None:
            tear()


def keys_card() -> list[str]:
    """The keys card of an invented rotation panel, before and after [t]."""
    import test_keys as tk  # noqa: PLC0415

    def body(case):
        case.findings(tk.master(tk.KEY, tk.ROLES))
        _code, lines = case.sur("a", "k", "t", "a", *tk.AFTER)
        start = next(index for index, line in enumerate(lines) if tk.KEYS_CARD in line)
        end = next(index for index, line in enumerate(lines)
                   if "Survey & ID (SUR) 9/14" in line)
        return lines[start:end]
    return _run_case(tk.TheKeysCardTests,
                     "test_the_time_key_keeps_the_quarter_for_this_survey", body)


def geo_cards() -> list[str]:
    """The GEO cards of the invented survey: subnatid1 with the override
    question and its yes, then urban, a category card with NUMBERS and
    COMPARE."""
    import test_card_override as t  # noqa: PLC0415

    def body(case):
        script = t.agent.AgentScript({t.FIXED: [(None, [t.submit(
            t.fixed_region(), reason_for_change="The person sets one region.")])]})
        # CHANGED (2026-11-14, flag and do not block): no question comes, so
        # the person types no "y".
        _code, lines, _text = case.run_geo(script, "yes", "s", t.FIXED, "a", "a")
        start = next(index for index, line in enumerate(lines)
                     if "Geography (GEO) 1/2" in line)
        return lines[start:]
    return _run_case(t.TheTalkTests, "test_a_change_with_no_block_asks_no_question", body)


def compare_block() -> list[str]:
    """The COMPARE block of an invented lstatus card with its count table."""
    import test_benchmark_counts as counts  # noqa: PLC0415

    return _run_case(counts.TheCardTests, "test_the_lstatus_card",
                     lambda case: case.card("lstatus"))


def issue_card() -> list[str]:
    """The issue card of the invented weight of the laptop fault."""
    import test_card_issue as issue  # noqa: PLC0415

    def body(case):
        with issue.laptop_fault(fixed=False):
            _code, lines, _held = case.sur(case.script(), *issue.BEFORE_WEIGHT,
                                           "k", "k", "k")
        start = next(index for index, line in enumerate(lines)
                     if line.endswith(" - weight"))
        end = next(index for index, line in enumerate(lines)
                   if index > start and line.startswith("weight >"))
        return lines[start:end]
    return _run_case(issue.IssueCardTests,
                     "test_the_laptop_fault_without_the_fix_gives_the_issue_card_and_goes_on",
                     body)


def end_table() -> list[str]:
    """The BENCHMARKS table at the end of the run, with the line of the
    missing inputs."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "lstatus"
        root.mkdir()
        rows = [{"key": "emp", "label": "employed", "ours": 61.2, "published": 60.1,
                 "gap": 1.1},
                {"key": "une", "label": "unemployed", "ours": 25.0, "published": 5.0,
                 "gap": 20.0}]
        (root / "comparison.json").write_text(json.dumps({"stored": {
            "variable": "lstatus", "held": True,
            "groups": [{"source": "ILOSTAT", "year": 2024, "ids": ["INVENTED_A"],
                        "words": [], "rows": rows, "year_flag": None}]}}))
        state = section_run.RunState()
        state.reviews["lstatus"] = section_run.CardReview(
            "lstatus", lambda: "approved", lambda: "", lambda: True, lambda: "done",
            lambda _names: False, lambda: "kept", lambda: None, attempt=lambda: root)
        shown, lines = say_screen()
        section_run.benchmark_table(shown, state)
        return lines


def two_rules() -> list[str]:
    """The override question of two rules, with the yes."""
    shown: list[str] = []

    def ask(prompt):
        shown.append(prompt + "y")
        return "y"

    screen = plan_page.Screen(say=shown.append, ask=ask)
    card_conversation.override_question(screen, {
        "lines": override_rules.question_lines(RULES),
        "prompt": override_rules.ask_prompt(2),
        "after": override_rules.answer_lines(2, "industrycat_isic")})
    return shown


CARDS = {"keys card": keys_card, "GEO cards with the override question": geo_cards,
         "COMPARE block": compare_block, "issue card": issue_card,
         "end table": end_table, "override question of two rules": two_rules}


def card_words(lines) -> str:
    """The words of a card for the comparison with rc23: no blank line, no
    wrap point, and a share of PANEL with no brackets ("(71.6%)" is
    "71.6%"), as rule 4 gives it. A line that ends in a hyphen after a
    letter wrapped inside a word, as "Post-" and "secondary", so the word
    is whole again: rc23 could wrap there, and the cards now do not."""
    text = re.sub(r"(?<=\w)-\n *(?=\w)", "-", ESCAPE.sub("", "\n".join(lines)))
    return re.sub(r"\((\d+(\.\d+)?%)\)", r"\1", " ".join(text.split()))


class TheSameWordsTests(unittest.TestCase):
    """Each kind of card holds the words of rc23. GOLDEN holds the words of
    each card, rendered by these functions with the code of release
    0.1.0-rc23 (commit 5cfa814f).

    CHANGED (2026-11-04, merge with the benchmark weights): GOLDEN holds
    the words of rc23 with the benchmark weights change, which adds one
    line under the rows of NUMBERS of the urban card. The check is the
    same: the card spacing changes no word."""

    # CHANGED (2026-11-14, flag and do not block): the GEO card shows no
    # override question now, so its words are the words of rc23 without the
    # question, the typed "y" and the answer lines.
    QUESTION_WORDS = (
        "Your change breaks this rule: 1. The GLD contract of subnatid1 does not "
        "list a fixed value. It lists the GLD variable kept from the data, a copy, "
        "a recode or a calculation. Do you want to override this rule? We do not "
        "recommend it. [y/N] y You overrode 1 rule. The card shows it as an "
        "override, and the do-file gets a note. ")

    # CHANGED (2026-11-14, [s] on every card): the words that release 25
    # adds to the words of rc23, as (card, rc23 words, new words). The keys
    # card shows [s] (mockup of 13 November, section 3, decision 1). The
    # first box of the GEO talk shows the tokens of one request (decision
    # 27). N stands for the token figure, which follows the size of the
    # opening.
    NEW_WORDS = (
        ("keys card", "[a] approve all [k] skip",
         "[a] approve all [s] spawn agent (billable) [k] skip", 2),
        ("GEO cards with the override question",
         "Esc stops this message. Ask the agent",
         "Esc stops this message. This talk uses the agent: about N tokens a "
         "request. Ask the agent", 1),
        # CHANGED (2026-11-20, the review key): each card of the card pass
        # ends its keys with "[r] review the cards" (mockup of 16 November,
        # screen 1). These three cards show in the card pass of a run. The
        # other words of rc23 stay.
        ("keys card", "show the harmonization code hhid and pid >",
         "show the harmonization code [r] review the cards hhid and pid >", 2),
        ("GEO cards with the override question",
         "show the harmonization code subnatid1 >",
         "show the harmonization code [r] review the cards subnatid1 >", 2),
        ("GEO cards with the override question",
         "show the harmonization code urban >",
         "show the harmonization code [r] review the cards urban >", 1),
        ("issue card",
         "approval is unavailable [s] spawn agent (billable) [k] skip [m] set to missing",
         "approval is unavailable [s] spawn agent (billable) [k] skip [m] set to missing "
         "[r] review the cards", 1))
    TOKEN_FIGURE = re.compile(r"(?<=the agent: about )[\d,]+(?= tokens a request\.)")

    def test_each_card_has_the_words_of_rc23(self):
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual(sorted(CARDS), sorted(golden))
        geo = "GEO cards with the override question"
        self.assertEqual(1, golden[geo].count(self.QUESTION_WORDS))
        golden[geo] = golden[geo].replace(self.QUESTION_WORDS, "")
        for name, old, new, count in self.NEW_WORDS:
            self.assertEqual(count, golden[name].count(old), old)
            golden[name] = golden[name].replace(old, new)
        for name, render in CARDS.items():
            with self.subTest(card=name):
                lines = render()
                self.assertGreater(len(lines), 5)
                self.assertEqual(golden[name],
                                 self.TOKEN_FIGURE.sub("N", card_words(lines)))
                # No line of a block or of the question is cut with "...". A
                # status line such as "Applying the change..." is not one.
                block = [line for line in lines if BLOCK_LINE.match(line)]
                self.assertGreater(len(block), 3)
                self.assertFalse(any(line.rstrip().endswith("...") for line in block))

    def test_the_cards_have_more_blank_lines_and_narrow_prose(self):
        # The other direction of the words test: the layout is not the one
        # of rc23. Each card with blocks has a blank line after each rule.
        lines = keys_card()
        rules = [index for index, line in enumerate(lines) if line == PLAIN_RULE]
        self.assertGreater(len(rules), 4)
        self.assertTrue(all(lines[index + 1] == "" for index in rules))
