"""The short card titles and the blue block labels (2026-10-02).

Added (2026-10-02, card titles). The owner's words, 2026-10-02:

* Titles: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every variable?
  Because we just want that at the very first... then in the succedding
  ones, it should jsut be Survey (SUR -- whatever SUR (say 1/10) whatever
  space dot space WAVE is in the do file template".
* Names: asked whether the first name comes from the agent or the do-file
  template, he answered "Ys the so file trmplate names".
* Colors: "no i like the blue". The block labels are the blue of the title
  box and the verdict rule.

The box "GLD HARMONIZATION · <survey>" shows once, before the first card
of a command. Each card title is "<template name> (<agent>) <k>/<n> ·
<variable>". The cards are the invented cards of test_card_layout.py. No
model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog  # noqa: E402
import test_card_layout as layout  # noqa: E402
import theme  # noqa: E402

TEMPLATE = HERE.parent / "templates" / "GLD_Harmonization_Template.do"
# A section title of the template: the line after "/*%%===", for example
# "\t2: Survey & ID".
SECTION = re.compile(r"^/\*%%=+\r?\n\t\d+: (?P<title>[^\r\n]+)\r?\n=+%%\*/",
                     re.MULTILINE)
SURVEY = "SYNTHETIC_SCHEMA_EXAMPLE"
SURVEY_BOX = f"GLD HARMONIZATION - {SURVEY}"


def template_sections() -> list[str]:
    return [match["title"].strip()
            for match in SECTION.finditer(TEMPLATE.read_text(encoding="utf-8"))]


class TheTemplateNameTests(unittest.TestCase):
    """The map next to schema_catalog.AGENTS names template sections."""

    def test_each_name_is_a_section_title_of_the_template(self):
        sections = template_sections()
        # The template has the sections 0 to 9.
        self.assertEqual(10, len(sections), sections)
        for code, name in schema_catalog.TEMPLATE_SECTIONS.items():
            with self.subTest(code=code):
                self.assertIn(name, sections)
        # The other direction: a name that is not a section title is not
        # found, so the test can fail.
        for name in ("Labor", "Survey", "Labor status", "Survey & id"):
            self.assertNotIn(name, sections)

    def test_every_agent_has_its_section_and_the_brief_map(self):
        self.assertEqual(set(schema_catalog.AGENT_CODES),
                         set(schema_catalog.TEMPLATE_SECTIONS))
        self.assertEqual({
            "SUR": "Survey & ID", "GEO": "Geography", "DEM": "Demography",
            "EDU": "Education", "LS": "Labour", "JOB": "Labour",
            "IND": "Labour", "OCC": "Labour", "WAGE": "Labour",
            # CHANGED (2026-11-12, section 10): the tenth agent. The blocks
            # of the second job are in the Labour section of the template.
            "SEC": "Labour",
        }, schema_catalog.TEMPLATE_SECTIONS)


class TheTitleTests(unittest.TestCase):
    """card_title: the template name, the agent, k/n and the variable."""

    def test_every_agent_variable_has_its_place(self):
        for agent in schema_catalog.AGENTS:
            section = schema_catalog.TEMPLATE_SECTIONS[agent.code]
            for place, variable in enumerate(agent.variables, start=1):
                with self.subTest(variable=variable):
                    title = review.card_title([variable])
                    self.assertEqual(
                        f"{section} ({agent.code}) {place}/{len(agent.variables)}"
                        f" · {variable}", title)
                    self.assertLessEqual(len(title), review.TITLE_WIDTH)

    def test_the_examples_of_the_brief(self):
        self.assertEqual("Survey & ID (SUR) 9/14 · wave", review.card_title(["wave"]))
        self.assertEqual("Labour (LS) 2/3 · lstatus", review.card_title(["lstatus"]))
        self.assertEqual("Geography (GEO) 1/2 · subnatid1",
                         review.card_title(["subnatid1"]))

    def test_a_card_of_several_variables_shows_the_range_and_the_names(self):
        self.assertEqual("Survey & ID (SUR) 7-8/14 · hhid, pid",
                         review.card_title(["hhid", "pid"]))
        # The six constants: the range 1-6, then the names.
        # CHANGED (2026-10-27, card no cuts): the title is whole, and the box
        # wraps it in two lines (review.title_lines). The assertions were
        # the title "... year..." cut with "..." and of TITLE_WIDTH
        # characters. The screen rule S6: "Never cut text with "...".".
        title = review.card_title(["harmonization", "countrycode", "year",
                                   "survname", "vermast", "veralt"])
        self.assertEqual("Survey & ID (SUR) 1-6/14 · harmonization, countrycode, "
                         "year, survname, vermast, veralt", title)
        self.assertEqual(["Survey & ID (SUR) 1-6/14 · harmonization, countrycode, year,",
                          " " * 27 + "survname, vermast, veralt"],
                         review.title_lines(title))
        self.assertTrue(all(len(line) <= review.TITLE_WIDTH
                            for line in review.title_lines(title)))
        # A gap in the members gives two runs, and the names keep the order
        # of the agent.
        self.assertEqual("Survey & ID (SUR) 1,3/14 · harmonization, year",
                         review.card_title(["year", "harmonization"]))

    def test_the_box_of_a_cut_title_keeps_the_width(self):
        # CHANGED (2026-10-27, card no cuts): the box gets the wrapped lines
        # of the title (review.title_lines), in place of the title cut with
        # "...". The box keeps the width, and it has two title rows.
        title = review.card_title(["harmonization", "countrycode", "year",
                                   "survname", "vermast", "veralt"])
        rows = theme.box("\n".join(review.title_lines(title))).replace(
            "\x1b[36m", "").replace("\x1b[0m", "").splitlines()
        self.assertEqual({theme.WIDTH}, {len(line) for line in rows})
        self.assertEqual(4, len(rows))
        # The other direction: an uncut title of 63 characters widens the box.
        self.assertEqual({theme.WIDTH + 1}, {len(line) for line in theme.box(
            "x" * (review.TITLE_WIDTH + 1)).replace("\x1b[36m", "").replace(
            "\x1b[0m", "").splitlines()})

    def test_an_automatic_variable_has_the_agent_of_its_parent_and_no_place(self):
        self.assertEqual("Education (EDU) · educat5", review.card_title(["educat5"]))
        self.assertEqual("Labour (IND) · industrycat4",
                         review.card_title(["industrycat4"]))
        self.assertEqual("Labour (OCC) · occup_skill",
                         review.card_title(["occup_skill"]))

    def test_a_name_with_no_agent_or_two_agents_shows_the_names_alone(self):
        # CHANGED (2026-10-04, build D2a): hsize is in DEM now, so the name
        # with no agent is panel (deferred). It was review.card_title(["hsize"])
        # == "hsize". Owner, 2026-10-04: "1 2 6 7".
        self.assertEqual("panel", review.card_title(["panel"]))
        self.assertEqual("Demography (DEM) 2/6 · hsize", review.card_title(["hsize"]))
        self.assertEqual("age, wave", review.card_title(["age", "wave"]))
        self.assertEqual("", review.card_title([]))


class TheSurveyBoxTests(unittest.TestCase):
    """The survey box shows once per screen, before the first card."""

    def setUp(self):
        self.cards = layout.Cards(self)

    def test_the_first_card_gets_the_survey_box_and_the_next_cards_do_not(self):
        screen, lines = layout.say_screen()
        self.assertFalse(screen.survey_shown)
        self.cards.variable()(screen)
        self.cards.unresolved()(screen)
        self.cards.lstatus()(screen)
        self.assertTrue(screen.survey_shown)
        self.assertEqual(1, lines.count(SURVEY_BOX))
        titles = ["Geography (GEO) 1/2 - subnatid1",
                  "Geography (GEO) 2/2 - urban",
                  "Labour (LS) 2/3 - lstatus"]
        places = [lines.index(title) for title in titles]
        self.assertEqual(sorted(places), places)
        # The survey box comes just before the first title, with one blank
        # line between them, and it is the first line with text.
        self.assertEqual(lines.index(SURVEY_BOX) + 2, places[0])
        self.assertEqual(SURVEY_BOX, next(line for line in lines if line))
        # No card title holds the survey name, and no line holds the old
        # title form.
        for title in titles:
            self.assertNotIn(SURVEY, title)
        self.assertFalse(any(f"{SURVEY} - " in line for line in lines), lines)
        self.assertNotIn("labor status", "\n".join(lines[:places[2] + 1]))

    def test_a_second_session_prints_the_survey_box_again(self):
        first, first_lines = layout.say_screen()
        self.cards.variable()(first)
        second, second_lines = layout.say_screen()
        self.cards.variable()(second)
        self.assertEqual(1, first_lines.count(SURVEY_BOX))
        self.assertEqual(1, second_lines.count(SURVEY_BOX))
        # The same card again on the first screen gets no second box.
        self.cards.variable()(first)
        self.assertEqual(1, first_lines.count(SURVEY_BOX))
        self.assertEqual(2, first_lines.count("Geography (GEO) 1/2 - subnatid1"))

    def test_the_failure_card_and_the_code_cards_use_the_same_box(self):
        screen, lines = layout.say_screen()
        review.card_box(screen, SURVEY, ["educat5"])
        review.card_box(screen, SURVEY, ["hhid", "pid"])
        self.assertEqual(["", SURVEY_BOX, "", "Education (EDU) - educat5", "",
                          "Survey & ID (SUR) 7-8/14 - hhid, pid"], lines)
        # A screen that is not a plan_page.Screen gets the box too.
        shown: list[str] = []

        class Bare:
            def box(self, title):
                shown.append(title)

        bare = Bare()
        review.card_box(bare, "", ["wave"])
        review.card_box(bare, "", ["wave"])
        self.assertEqual(["GLD HARMONIZATION · survey",
                          "Survey & ID (SUR) 9/14 · wave",
                          "Survey & ID (SUR) 9/14 · wave"], shown)

    def test_the_styled_screen_has_the_two_cyan_boxes_and_blue_labels(self):
        lines = layout.render(self.cards.variable(), styled=True)
        text = "\n".join(lines)
        self.assertIn(theme.box(f"GLD HARMONIZATION · {SURVEY}"), text)
        self.assertIn(theme.box("Geography (GEO) 1/2 · subnatid1"), text)
        self.assertEqual(1, text.count("GLD HARMONIZATION"))
        labels = layout.label_lines(lines)
        self.assertTrue(labels)
        for index in labels:
            self.assertTrue(lines[index].startswith(
                "  " + theme.COLORS["c"] + layout.plain_label(lines[index])))
        self.assertNotIn("\x1b[35m", text)

    def test_the_screen_starts_with_no_survey_box_shown(self):
        self.assertFalse(plan_page.Screen(say=lambda _line: None).survey_shown)


if __name__ == "__main__":
    unittest.main()
