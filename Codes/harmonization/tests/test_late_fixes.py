"""The four late fixes of B1 cards, in build B2 (L1 to L4).

Added (2026-10-01, B2 new constructions, stage 3). The free simulation of
the B1 run found four faults in B1 cards. The B2 spec ("Late additions",
2026-10-01) lists them, inside the approved B1 spec: "L1 the type check
accepts a numpy integer (int_year and int_month); L2 LOGIC shows the fixed
template lines (unitwage); L3 a cut NOTES line ends with "..."; L4 the
prompts name read_questionnaire_file only when a request offers it."

Every value, column and text in here is invented. No model call and no
network call happen. Each fix is tested in both directions.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import numpy  # noqa: E402

import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import section_session  # noqa: E402
from test_checker_layer import finding, result  # noqa: E402
from test_schema_catalog import base  # noqa: E402
import test_section_session as session_tests  # noqa: E402

FILE_TOOL = section_session.FILE_TOOL
PROMPTS = HERE.parent / "prompts"


def copy_of(variable):
    proposal = base(variable)
    proposal["construction"]["conversion"] = "identity"
    return proposal


class TheNumpyTypeTests(unittest.TestCase):
    """L1: a correct copy of Year gave a type_domain fail on every row."""

    def test_a_numpy_integer_passes_integer(self):
        for variable, values in (("int_year", [numpy.int64(2024), numpy.int64(2025)]),
                                 ("int_month", [numpy.int64(1), numpy.int32(12)]),
                                 ("int_year", [numpy.float64(2024.0), None])):
            with self.subTest(variable=variable, values=values):
                report = result(variable, values, p=copy_of(variable))
                self.assertEqual("pass", finding(report, "type_domain")["status"])

    def test_a_fraction_in_an_integer_is_a_review(self):
        # CHANGED (2026-10-02, lighter checks): the name said "still fails";
        # the assertions below say 'review' since the domain flag build. The
        # approved plan of the lighter checks (owner: "Ok") renames the test
        # to match its assertion. No assertion changed.
        # CHANGED (2026-10-02, domain flag): a fraction in an integer variable
        # and a month outside 1 to 12 are a review with their count, not a
        # fail. Owner, 2026-10-02: "This is over engineered. It should just
        # show me the numbers rather than deny the coding proposal." Only a
        # type fault (text in a number, a non-finite number) still fails,
        # because the output column cannot store it. The count is checked,
        # so the review still finds every such value.
        for values in ([1.5, 2024], [numpy.float64(2024.5)]):
            with self.subTest(values=values):
                report = result("int_year", values, p=copy_of("int_year"))
                domain = finding(report, "type_domain")
                self.assertEqual(("review", 1, 1), (domain["status"],
                                                    domain["metrics"]["affected_rows"],
                                                    domain["metrics"]["whole_rows"]))
        # A month outside 1 to 12, as a numpy integer too, is outside the range.
        report = result("int_month", [numpy.int64(13)], p=copy_of("int_month"))
        domain = finding(report, "type_domain")
        self.assertEqual(("review", 1, {"min": 1, "max": 12}),
                         (domain["status"], domain["metrics"]["range_rows"],
                          domain["metrics"]["range"]))
        # The other direction: text in int_year still fails.
        report = result("int_year", ["2024", 2024], p=copy_of("int_year"))
        domain = finding(report, "type_domain")
        self.assertEqual(("fail", 1), (domain["status"], domain["metrics"]["type_rows"]))


class TheFixedLineTests(unittest.TestCase):
    """L2: the unitwage card said "every row in scope gets 5 (Monthly)", but
    the block adds `replace unitwage = . if mi(wage_no_compen)`."""

    def logic(self, proposal):
        screen = plan_page.Screen(say=lambda _line: None)
        return review._variable_logic_lines(screen, proposal, Path("unused"))

    def test_the_unitwage_card_names_its_template_line(self):
        proposal = base("unitwage")
        proposal["construction"] = {
            "strategy": "fixed_value_or_metadata", "value": 5,
            "context_basis": "The invented form prints a monthly wage.",
            "evidence_refs": ["e1"], "explanation": "One pay period."}
        lines = self.logic(proposal)
        self.assertEqual("every row in scope gets 5 (Monthly)", lines[0])
        self.assertEqual("template line: unitwage is blank where wage_no_compen "
                         "is blank", lines[-1])
        self.assertEqual(["template line: whours is blank where lstatus is not 1"],
                         review.fixed_rule_lines("whours"))
        self.assertEqual(["template line: lstatus is blank where age < minlaborage"],
                         review.fixed_rule_lines("lstatus"))

    def test_a_card_with_no_fixed_line_shows_nothing_new(self):
        lines = self.logic(geo.urban_recode())
        self.assertFalse(any(line.startswith("template line") for line in lines))
        self.assertEqual([], review.fixed_rule_lines("urban"))


class TheCutNoteTests(unittest.TestCase):
    """L3: each note shows its first two lines and stopped in the middle of a
    sentence with no mark.

    CHANGED (2026-10-15, reply style): a note shows every folded line and
    has no "..." cut. test_a_long_note_ends_with_the_mark asserted 2 lines
    and an end "..."; it is now test_a_long_note_shows_every_line, which
    asserts every word of the note in its order, no "...", and each line
    within the card width. The owner's rule of 2026-10-08 is no cut on the
    screens ("we don't like trunctation")."""

    LONG = ("limit: " + "The invented survey prints a long note about the "
            "reference period of the question and its many skip rules. " * 4)

    def test_a_long_note_shows_every_line(self):
        lines = review._note(self.LONG)
        self.assertGreater(len(lines), 2)
        self.assertEqual(" ".join(self.LONG.split()), " ".join(lines))
        self.assertFalse(any(line.endswith("...") for line in lines))
        width = review.LINE_LIMIT - review.CARD_LABEL - 4
        self.assertTrue(all(len(line) <= width for line in lines))
        proposal = base("urban")
        proposal["limitations"] = [{"affected_refs": [], "issue": self.LONG,
                                    "needed_evidence": "A code list."}]
        noted = review._note_lines(proposal)
        self.assertFalse(any(line.endswith("...") for line in noted))
        self.assertIn(" ".join(self.LONG.split()), " ".join(noted))

    def test_a_short_note_has_no_mark(self):
        self.assertEqual(["limit: Code 99 has no documented name."],
                         review._note("limit: Code 99 has no documented name."))
        two = review._note("limit: " + "word " * 25)
        self.assertEqual(2, len(two))
        self.assertFalse(two[-1].endswith("..."))


class ThePromptToolTests(unittest.TestCase):
    """L4: the prompts named read_questionnaire_file, but no request offered
    it."""

    # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone with the
    # lstatus session, so it left the list. The fill and the find prompts
    # hold LS section passages now, so each text first goes through
    # prompt_for_section, for LS and for GEO, as in a session. The owner
    # asked to "move lstatus onto the normal LS fill with the coming
    # routes".
    NAMES = ("section-fill.md", "variable-specialist.md",
             "section-find.md", "lstatus-questionnaire-reader.md")

    def test_the_prompt_text_follows_the_offered_tools(self):
        # CHANGED (2026-10-06, document map): the find and the read prompts
        # hold the map passage between map marker lines, so each text first
        # goes through qx.prompt_for_map, with and without a map, as in a
        # session. The assertions are the same.
        offered = [{"name": FILE_TOOL}, {"name": "read_column_profiles"}]
        for name, section, has_map in (
                (name, section, has_map) for name in self.NAMES
                for section in ("LS", "GEO") for has_map in (False, True)):
            with self.subTest(prompt=name, section=section, has_map=has_map):
                text = section_session.prompt_for_section(
                    qx.prompt_for_map(
                        (PROMPTS / name).read_text(encoding="utf-8"), has_map),
                    section)
                self.assertIn("<!-- tool: read_questionnaire_file -->", text)
                kept = section_session.prompt_for_tools(text, offered)
                gone = section_session.prompt_for_tools(text, offered[1:])
                self.assertIn("`read_questionnaire_file`", kept)
                self.assertNotIn("read_questionnaire_file", gone)
                for body in (kept, gone):
                    self.assertNotIn("<!--", body)
                    self.assertNotIn("\u2014", body)

    def test_the_find_session_names_the_tool_only_with_a_listed_file(self):
        import openpyxl  # noqa: PLC0415

        session_tests.SectionSessionCase.setUp(self)
        runners: list = []
        qx.find_or_load(self.root, geo.write_geo_payload(self), section="GEO",
                        runner_factory=geo.factory(runners, [[(qx.FIND_TOOL,
                                                              geo.good_find())]]))
        self.assertNotIn(FILE_TOOL, [tool["name"] for tool in runners[0].tools])
        self.assertNotIn("read_questionnaire_file", runners[0].system)
        folder = self.root / "Doc" / "Questionnaires"
        book = openpyxl.Workbook()
        book.active["A1"] = "Q12 Is this dwelling in a town?"
        book.save(folder / "roster.xlsx")
        data = (folder / "roster.xlsx").read_bytes()
        shared = geo.geo_shared(self)
        shared["questionnaires"]["files"] = [{
            "id": "roster", "ref": "Doc/Questionnaires/roster.xlsx",
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}]
        runners = []
        qx.find_or_load(self.root, geo.write_geo_payload(self, shared=shared),
                        section="GEO",
                        runner_factory=geo.factory(runners, [[(qx.FIND_TOOL,
                                                              geo.good_find())]]))
        self.assertIn(FILE_TOOL, [tool["name"] for tool in runners[0].tools])
        self.assertIn("Use `read_questionnaire_file` to read a listed file",
                      runners[0].system)


if __name__ == "__main__":
    unittest.main()
