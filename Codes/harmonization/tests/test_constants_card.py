"""The six survey constants by code, on one card (build B2, spec S1).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S1: "Code fills harmonization ("GLD"),
countrycode, year, survname, vermast and veralt from the folder names ... No
model call." "One summary card for the six, with one approval: a table of
variable, value and basis, and the keys [a] approve all, [k] skip and [c]
code. No [s], because no model is involved." "A folder name that does not
fit the pattern sends that variable to the SUR fill batch."

The survey is the invented survey of the whole run (run_fixtures.py), with
an invented folder name whose country code is in the countrycode enum
(ARM_2024_LFS), so all six constants fit (B2 plan, R6). The other direction
uses XYZ, which is not in the enum. Every column and value is invented. One
scripted runner answers every session, so no model call and no network
call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import code_built  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402

# After the constants card: the keys_unclear cards of hhid and pid (the
# fixture writes no unique-id-findings.json) and the six no_source cards.
AFTER = ("k",) * 8
# CHANGED (2026-10-26, set to missing): [m] follows [k]. Owner, 2026-10-26:
# "a s k c and m for missing".
# CHANGED (2026-11-14, [s] on every card): the group card of a run has [s]
# with "(billable)", and [c] goes to the next line (the approved mockup).
# The row had no [s].
KEYS = ("[a] approve all   [s] spawn agent (billable)   [k] skip   [m] set to missing\n"
        "[c] show the harmonization code")


class ConstantsCase(rf.RunCase):
    """The invented survey of the whole run, with another folder name."""

    survey_name = "ARM_2024_LFS"
    extra_columns: dict = {}

    def setUp(self):
        fixtures = rf.payload_fixtures
        names = {"SURVEY_ID": self.survey_name,
                 "MASTER": f"{self.survey_name}_V01_M",
                 "HARMONIZED": f"{self.survey_name}_V01_M_V01_A_GLD"}
        for name, value in names.items():
            patcher = mock.patch.object(fixtures, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        if self.extra_columns:
            real = fixtures.PayloadBuilderTests.plant
            columns = dict(self.extra_columns)

            def plant(case, *, extra_columns=None, **options):
                return real(case, extra_columns={**(extra_columns or {}), **columns},
                            **options)

            patcher = mock.patch.object(fixtures.PayloadBuilderTests, "plant", plant)
            patcher.start()
            self.addCleanup(patcher.stop)
        super().setUp()

    def sur(self, *answers, script=None):
        script = script or rf.RunScript()
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual([], held, "\n".join(lines))
        return code, lines, script

    def boxes(self, lines):
        """The card titles in the order the run shows them.

        CHANGED (2026-10-02, card titles): read with rf.shown_cards, because
        no card title holds "GLD HARMONIZATION - ARM_2024_LFS - " now. The
        constants card is still "survey constants" here. Owner, 2026-10-02:
        "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every variable?"."""
        return rf.shown_cards(lines)

    def attempt(self, variable):
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def task(self, variable):
        return json.loads((self.attempt(variable) / "task.json").read_text())

    def card(self, lines):
        # CHANGED (2026-10-02, card titles): the card starts at its own title,
        # "Survey & ID (SUR) <places>/14 - <members>", in place of
        # "GLD HARMONIZATION - ARM_2024_LFS - survey constants".
        # CHANGED (2026-10-27, card no cuts): the title takes two lines, so
        # the card starts at the first line of its title (rf.title_starts).
        first = next(line for line, card in zip(rf.title_starts(lines),
                                                 rf.shown_cards(lines))
                     if card == rf.CONSTANTS_CARD)
        start = lines.index(first)
        end = next(index for index, line in enumerate(lines)
                   if line.startswith("survey constants >"))
        return "\n".join(lines[start:end])


class TheConstantsCardTests(ConstantsCase):

    def test_six_code_attempts_one_card_and_a_approves_all(self):
        code, lines, script = self.sur("a", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["survey constants", "hhid", "pid", "wave", "int_year",
                          "int_month", "weight", "weight_q", "survey"],
                         self.boxes(lines))
        # Added (2026-10-02, card titles): the survey box shows once, before
        # the constants card. The card title holds the places 1 to 6 of SUR
        # and the names, cut to the box width with "...".
        # CHANGED (2026-10-27, card no cuts): the title is whole in two
        # lines; the second starts under the first name. The assertions were
        # the one line "... year..." of TITLE_WIDTH characters.
        title = "Survey & ID (SUR) 1-6/14 - harmonization, countrycode, year,"
        self.assertEqual(1, lines.count("GLD HARMONIZATION - ARM_2024_LFS"))
        # The plain box is one line after a blank line.
        self.assertEqual(lines.index("GLD HARMONIZATION - ARM_2024_LFS") + 2,
                         lines.index(title))
        self.assertEqual(" " * 27 + "survname, vermast, veralt",
                         lines[lines.index(title) + 1])
        self.assertLessEqual(len(title), review.TITLE_WIDTH)
        self.assertFalse(any(line.startswith("GLD HARMONIZATION - ARM_2024_LFS - ")
                             for line in lines))
        card = self.card(lines)
        for name, value, basis in (
                ("harmonization", '"GLD"', code_built.GLD_BASIS),
                ("countrycode", '"ARM"', "from the folder name ARM_2024_LFS"),
                ("year", "2024", "from the folder name ARM_2024_LFS"),
                ("survname", '"LFS"', "from the folder name ARM_2024_LFS"),
                ("vermast", '"V01"', "from the folder name ARM_2024_LFS_V01_M"),
                ("veralt", '"V01"', "from the folder name ARM_2024_LFS_V01_M_V01_A_GLD")):
            with self.subTest(variable=name):
                self.assertRegex(card, rf"\n {{11}}{name} +{value} +{basis}\n")
                task = self.task(name)
                self.assertEqual(("code_built", basis), (task["origin"], task["basis"]))
                self.assertEqual("approved", review.outcome(self.attempt(name)))
                self.assertIn(f"{name} approved", text)
        self.assertIn("No model call.", card)
        self.assertIn("A wrong value means a wrong folder name.", card)
        self.assertNotIn("Not on this card", card)
        # Added (2026-10-02, card cuts): WHAT says "computed by code" on a
        # line of its own, with no "proposal: proposed". Owner, 2026-10-02:
        # "Yes to the four options in screen report".
        self.assertRegex(card, r"\n {11}computed by code\n")
        self.assertNotIn("proposal: proposed", card)
        # CHANGED (2026-11-14, [s] on every card): the key row with [s] is in
        # KEYS. The test also asserted no "spawn agent" on the card.
        self.assertIn(KEYS, text)
        # The checker compares each value with the folder (metadata_value).
        # CHANGED (2026-10-01, B4b item 15): the test asserted the member
        # status line "harmonization pass, countrycode pass, ..." of the
        # CHECKER block. The card has no CHECKER block and no member status
        # line now, so the test asserts that and reads the status of each
        # member from its checker.json. Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that".
        self.assertNotIn("CHECKER", card)
        self.assertNotIn("harmonization pass", card)
        for name in code_built.CONSTANTS:
            with self.subTest(checker=name):
                checker = json.loads((self.attempt(name)
                                      / review.CHECKER_RECORD).read_text())
                self.assertEqual("pass", checker["status"])
        # No constant joins the fill, and no fill runs, because the scripted
        # find finds no other column. CHANGED (2026-10-04, find variables):
        # the comment said "the find covers the payload tasks". The find now
        # covers the find variables only (here hhid, pid and the six model
        # variables). The assertion does not change.
        self.assertEqual([], script.sections("section_fill_task"))
        self.assertIn("SUR: 6 approved, 0 skipped, 8 unresolved, 0 open", text)

    def test_k_skips_all_six(self):
        code, lines, _script = self.sur("k", *AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        for name in code_built.CONSTANTS:
            with self.subTest(variable=name):
                attempt = self.attempt(name)
                self.assertTrue((attempt / review.SKIP_RECORD).is_file())
                self.assertFalse((attempt / review.APPROVAL_RECORD).exists())
                self.assertEqual("skipped", review.outcome(attempt))

    def test_c_shows_six_blocks_and_s_opens_the_talk(self):
        # CHANGED (2026-11-14, [s] on every card): "s" and "spawn" open the
        # talk of the group, and an empty line ends each talk before a
        # request. The test asserted two lines CODE_BUILT_NO_SPAWN.
        code, lines, _script = self.sur("c", "s", "", "spawn", "", "k", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        for name in code_built.CONSTANTS:
            block = (self.attempt(name) / review.RENDERED_BLOCK).read_text()
            for row in block.rstrip("\n").splitlines():
                if row.strip():
                    self.assertTrue(any(row.strip() in line for line in lines),
                                    (name, row))
        self.assertEqual(0, text.count(review.CODE_BUILT_NO_SPAWN))
        self.assertEqual(2, text.count(card_conversation.TALK_QUESTION))
        self.assertFalse(any((self.attempt(name) / review.RETRY_RECORD).exists()
                             for name in code_built.CONSTANTS))

    def test_the_end_of_input_saves_nothing_and_a_rerun_shows_the_card(self):
        code, lines, _script = self.sur()
        self.assertEqual(2, code, "\n".join(lines))
        self.assertIsNone(review.inspect_attempt(self.attempt("year")).decision)
        code, lines, script = self.sur("a", *AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual("survey constants", self.boxes(lines)[0])
        # The rerun reuses the code attempts and the find: no request.
        self.assertEqual([], script.sessions)

    # CHANGED (2026-10-27, check audit): the test asserted that a member whose
    # metadata_value fails makes [a] unavailable ("FAIL year: metadata value"
    # under the verdict and "A fail result cannot be approved."), and that
    # every member is skipped. metadata_value gives review now (item CF-11,
    # owner: "checks flag, never block"), so the card is ready for a
    # decision, NUMBERS shows one flag line with the documented value and the
    # count, and [a] approves every member.
    def test_a_member_that_differs_from_its_document_gets_a_flag(self):
        # A wrong trusted value for year makes metadata_value review year.
        expected = code_built.expected_constants

        def wrong(survey):
            return {**expected(survey), "year": 2023}

        with mock.patch.object(code_built, "expected_constants", side_effect=wrong):
            code, lines, _script = self.sur("a", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        card = self.card(lines)
        self.assertNotIn("year fail", card)
        self.assertFalse(any(line.startswith("FAIL year: metadata value")
                             for line in card.splitlines()), card)
        self.assertIn("year: differs from the documented value 2023: 4 people",
                      " ".join(card.split()))
        self.assertIn("Ready for your decision", card)
        self.assertIn(KEYS, text)
        self.assertNotIn("A fail result cannot be approved.", text)
        for name in code_built.CONSTANTS:
            self.assertEqual("approved", review.outcome(self.attempt(name)))


class AnInvalidCountryCodeTests(ConstantsCase):
    """XYZ is not in the countrycode enum, so countrycode joins the fill."""

    survey_name = "XYZ_2024_LFS"

    def test_countrycode_joins_the_fill_and_the_card_has_five_members(self):
        script = rf.RunScript()
        script.find_columns["countrycode"] = ["respondent_name"]
        code, lines, _script = self.sur("a", "k", *AFTER, script=script)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        card = self.card(lines)
        self.assertNotIn("countrycode", card.split("NOTES")[0])
        self.assertIn("Not on this card: countrycode.", card)
        fills = [item["opening"] for item in script.sessions
                 if item.get("kind") == "section_fill_task"]
        self.assertEqual(1, len(fills))
        self.assertEqual(["countrycode"], [task["variable"] for task in
                                           fills[0]["tasks"]["variables"]])
        self.assertNotEqual("code_built", self.task("countrycode").get("origin"))
        self.assertEqual(["survey constants", "countrycode"], self.boxes(lines)[:2])
        for name in ("harmonization", "year", "survname", "vermast", "veralt"):
            self.assertEqual("approved", review.outcome(self.attempt(name)))


class AnAssembledYearTests(ConstantsCase):
    """Decision B2-D24: an assembled column year stays as year_src."""

    extra_columns = {"year": [2023, 2023, 2023, 2023]}

    def test_the_assembled_year_stays_as_year_src(self):
        # CHANGED (2026-10-01, B4b item 15): the answers were ("a", "reviewed",
        # ...) and the test asserted "year review" on the card. [a] approves
        # at once now, and the card has no member status line, so the test
        # reads the status review from the checker.json of year. Owner,
        # 2026-10-01: "Can we also remove the checker in the output? we dont
        # need that"; the spec: "The "Type reviewed" prompt goes away."
        code, lines, _script = self.sur("a", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        proposal = json.loads((self.attempt("year") / "proposal.json").read_text())
        self.assertEqual([{"source_id": "year", "name": "year_src"}],
                         proposal["preserve_and_compare"]["preserved_names"])
        self.assertNotIn("year review", self.card(lines))
        self.assertEqual("review", json.loads(
            (self.attempt("year") / review.CHECKER_RECORD).read_text())["status"])
        self.assertEqual("approved", review.outcome(self.attempt("year")))
        block = (self.attempt("year") / review.RENDERED_BLOCK).read_text()
        self.assertIn("year_src", block)


class AnAssembledYearAndSrcTests(ConstantsCase):
    """The other direction of B2-D24: year_src is a column too, so code
    builds nothing for year, and year joins the fill."""

    extra_columns = {"year": [2023] * 4, "year_src": [2023] * 4}

    def test_year_joins_the_fill(self):
        code, lines, _script = self.sur("a", "k", *AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("Not on this card: year.", self.card(lines))
        self.assertEqual("no_source", self.task("year")["origin"])
        self.assertEqual(["survey constants", "year"], self.boxes(lines)[:2])


if __name__ == "__main__":
    unittest.main()
