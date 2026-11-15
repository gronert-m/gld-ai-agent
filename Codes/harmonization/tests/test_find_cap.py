"""The column cap of the find and the LS passage of the find prompt.

Added (2026-10-20, find cap). Owner, 2026-10-20: "the Labor status for tier
1 should have the same logic as the lstatus find agent in the main. I think
in general, we should raise it to 25 columns for candidates for all, not
just Tier 1 or lstatus but make sure this is the maximum not populate 25
columns by default".

- A find entry lists up to 25 columns (questionnaire_extract.
  MAX_FIND_COLUMNS). It was 5. An entry still needs one column, and the
  list of question ids has no cap.
- The find prompt says that 25 is a maximum and not a target.
- The LS passage of the find prompt names the questions of the LS reader
  (lstatus-questionnaire-reader.md): own-use production and the filter
  questions among them. It also has a line for icls_v.

Each check runs in both directions. Every column name and question is
invented. No model call and no network call happen.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402

PAGES = {"labor-form": 2}
# The 6 GEO columns, then invented names up to 30 columns.
COLUMNS = [column["variable"] for column in geo.geo_columns()] + [
    f"invented_{index:02d}" for index in range(1, 25)]
READER = HERE.parent / "prompts" / "lstatus-questionnaire-reader.md"


def flat(text: str) -> str:
    return " ".join(text.split())


def output_schema(variable: str) -> dict:
    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class TheCapTests(unittest.TestCase):
    def setUp(self):
        self.schema = qx.find_schema(
            {name: output_schema(name) for name in geo.GEO}, geo.GEO)

    def check(self, columns, question_ids=("Q11",), questions=None):
        find = geo.good_find()
        if questions is not None:
            find["questions"] = questions
        find["shortlist"]["urban"] = {"columns": list(columns),
                                      "question_ids": list(question_ids)}
        return qx.validate_find(find, self.schema, PAGES, COLUMNS, geo.GEO)

    def test_the_cap_is_25(self):
        self.assertEqual(25, qx.MAX_FIND_COLUMNS)
        entry = self.schema["properties"]["shortlist"]["properties"]["urban"]
        shapes = entry.get("oneOf") or [entry]
        columns = next(shape["properties"]["columns"] for shape in shapes
                       if shape.get("properties", {}).get("columns", {})
                       .get("minItems") == 1)
        self.assertEqual(qx.MAX_FIND_COLUMNS, columns["maxItems"])
        self.assertEqual(1, columns["minItems"])

    def test_6_to_25_columns_pass(self):
        for count in (1, 5, 6, 12, 25):
            with self.subTest(columns=count):
                self.assertEqual([], self.check(COLUMNS[:count]))

    def test_26_columns_are_refused(self):
        self.assertEqual(26, len(COLUMNS[:26]))
        self.assertIn("/shortlist/urban/columns (maxItems)",
                      self.check(COLUMNS[:26]))

    def test_an_entry_still_needs_one_column(self):
        # urban allows no fixed value, so an empty list is refused as before.
        found = self.check([])
        self.assertTrue(any(item.startswith("/shortlist/urban") for item in found),
                        found)

    def test_more_question_ids_than_columns_pass(self):
        questions = [geo.question(f"Q{number}", 1 + number % 2)
                     for number in range(10, 40)]
        ids = [question["id"] for question in questions]
        self.assertEqual([], self.check(COLUMNS[:2], ids, questions))
        # The other direction: an id that no question has is still refused.
        self.assertIn("/shortlist/urban/question_ids/30 (unknown question id)",
                      self.check(COLUMNS[:2], ids + ["Q99"], questions))

    def test_a_saved_find_of_5_columns_stays_valid(self):
        old = geo.good_find()
        old["shortlist"]["urban"]["columns"] = COLUMNS[:5]
        self.assertEqual([], qx.validate_find(copy.deepcopy(old), self.schema,
                                              PAGES, COLUMNS, geo.GEO))


class ThePromptTests(unittest.TestCase):
    def setUp(self):
        self.text = qx.FIND_PROMPT.read_text(encoding="utf-8")

    def test_the_prompt_names_the_cap_as_a_maximum(self):
        text = flat(self.text)
        self.assertIn(f"up to {qx.MAX_FIND_COLUMNS} names from the column index "
                      "that can give the variable, the best first.", text)
        self.assertIn("The limit is a maximum, so do not add a column only to "
                      "fill the list.", text)
        self.assertIn(f"in the limit of {qx.MAX_FIND_COLUMNS}.", text)
        self.assertNotIn("up to 5 names", text)
        self.assertNotIn("limit of 5.", text)

    def test_the_tool_names_the_cap(self):
        session = object.__new__(qx.SectionFindSession)
        session.schema = {}
        description = qx.SectionFindSession._tool(session)["description"]
        self.assertIn(f"up to {qx.MAX_FIND_COLUMNS} columns", description)
        self.assertNotIn("up to five columns", description)


class TheLsPassageTests(unittest.TestCase):
    """The LS passage follows the checklist of the LS reader."""

    # The items of the reader list, as both prompts word them.
    ITEMS = (
        "work for pay or profit, and work in a family business or farm;",
        "a job or business that the person did not work at in the reference "
        "week, and the reason for the absence;",
        "job search, the search methods, and availability for work;",
        "the reasons for not searching or not being available;",
        "a provided labor-status question, when the questionnaire has one",
    )

    def setUp(self):
        text = qx.FIND_PROMPT.read_text(encoding="utf-8")
        self.ls = flat(section_session.prompt_for_section(text, "LS"))
        self.geo = flat(section_session.prompt_for_section(text, "GEO"))
        self.tier = flat(section_session.prompt_for_section(
            text, None, ["urban", "lstatus", "icls_v"]))
        self.no_ls = flat(section_session.prompt_for_section(
            text, None, ["urban", "subnatid1"]))

    def test_the_passage_names_own_use_production_and_icls_v(self):
        for text in (self.ls, self.tier):
            with self.subTest(text=text[:30]):
                self.assertIn("own-use production: work that produces goods "
                              "mainly for the household's own use;", text)
                self.assertIn("the filter questions that decide who is asked "
                              "these questions.", text)
                self.assertIn("List a needed question even when you find no "
                              "column for it.", text)
                # CHANGED (2026-11-14, Issue 56): the bullet no longer says that
                # ICLS-19 excludes the own-use producers. That sentence made an
                # own-use question a cue for ICLS-19.
                self.assertIn("icls_v: list the questions that decide the labor "
                              "definition, the own-use production questions "
                              "included. An own-use production question alone "
                              "does not decide icls_v.", text)
                self.assertIn('lstatus needs the questions of the labor module. '
                              'Classify it "several questions".', text)
        # The other direction: a find with no LS variable gets no LS passage.
        for text in (self.geo, self.no_ls):
            with self.subTest(text=text[:30]):
                self.assertNotIn("own-use production", text)
                self.assertNotIn("icls_v", text)
                self.assertNotIn("labor_universe", text)

    def test_the_passage_holds_the_items_of_the_reader(self):
        reader = flat(READER.read_text(encoding="utf-8"))
        for item in self.ITEMS:
            with self.subTest(item=item):
                self.assertIn(item, reader)
                self.assertIn(item, self.ls)
        self.assertIn("own-use production", reader)
        self.assertIn("filter questions that decide who is asked these "
                      "questions", reader)

    def test_the_old_four_roles_are_gone(self):
        self.assertNotIn("the job absence question, the job search question "
                         "and the availability question", self.ls)

    def test_the_labor_universe_and_minlaborage_rules_stay(self):
        self.assertIn("When the schema offers `labor_universe`, record the "
                      "printed labor-module filter", self.ls)
        self.assertIn("no separate labor reader runs for a combined batch.",
                      self.ls)
        self.assertIn("minlaborage with no listed document:", self.ls)

    def test_the_prompt_has_no_em_dash(self):
        self.assertNotIn("—", qx.FIND_PROMPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
