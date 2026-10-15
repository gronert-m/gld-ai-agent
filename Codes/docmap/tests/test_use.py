"""Tests of the map slice and the free recall check (docmap_use).

Added (2026-10-06, document map). Both directions: a survey with no stored
map, or with outline-only maps, gets no slice; a mapped survey gets the
pages and facts of the agent, and a refuted claim is left out. The recall
check records the pages that a find cited outside the map and each absence
that the find contradicts, and the slice then leaves those out. The texts
are invented.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docmap_fakes as fakes  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402
import docmap_use as use  # noqa: E402
import test_mapper as cases  # noqa: E402


def documents(plan):
    """The holder of the harmonization document list for the plan."""
    return {"questionnaires": {"documents": [
        {"id": f"doc-{index}", "ref": f"X_V01_M/Doc/Questionnaires/{item.file}",
         "sha256": item.sha256, "pages": 3}
        for index, item in enumerate(plan.documents, 1)]}}


def question(document_id, page, **fields):
    held = {"id": f"Q{page}", "document_id": document_id, "page": page,
            "routing": None, "universe": None, "reference_period": None}
    held.update(fields)
    return held


class SliceTests(cases.MapperCase):
    def test_no_stored_map_gives_no_slice(self):
        survey = self.survey()
        plan = mapper.prepare(survey, copy_from_siblings=False)
        # The outline-only maps exist, but they hold no model fact.
        self.assertIsNone(use.slice_for(survey, documents(plan), "LS"))
        empty = self.survey("NEW_2024_LFS")
        self.assertIsNone(use.slice_for(empty, {"questionnaires": {
            "documents": []}}, "LS"))

    def test_a_mapped_survey_gets_the_pages_and_the_facts(self):
        survey = self.survey()
        plan, _, _ = self.run_map(survey, [cases.good_answer()])
        found = use.slice_for(survey, documents(plan), "LS")
        main, roster = found["documents"]
        self.assertEqual("LS", found["section"])
        self.assertEqual("2-3", main["pages"])
        self.assertEqual('p2: "A. Activity in the reference week"', main["anchor"])
        self.assertEqual('15 (p1: "aged 15 years and above")',
                         main["facts"]["min_age"])
        self.assertEqual(["provided_status"], main["not_printed"])
        # Code found routing lines on pages 2 and 3 of the section.
        self.assertEqual("2-3", main["routing_pages"])
        self.assertNotIn("no_routing", main)
        self.assertEqual("none (hint)", roster["questions"])
        self.assertNotIn("map", main)

    def test_a_refuted_claim_is_left_out(self):
        survey = self.survey()
        bad = cases.wrong_quote_answer()
        plan, _, _ = self.run_map(survey, [bad, bad, bad])
        main = use.slice_for(survey, documents(plan), "LS")["documents"][0]
        self.assertNotIn("anchor", main)
        self.assertIn("universe", main["facts"])

    def test_a_partial_map_says_so(self):
        survey = self.survey(questionnaires={"main.pdf": cases.MAIN})
        first = cases.good_answer(roster=None)
        first["documents"][0]["sections"]["LS"] = fakes.section(
            [[2, 2]], (2, "A. Activity in the reference week"))
        with mock.patch.object(mapper, "MAX_CALL_PAGES", 2):
            plan, _, _ = self.run_map(survey, [first] + ["no json"] * 3)
        entry = use.slice_for(survey, documents(plan), "LS")["documents"][0]
        self.assertEqual("partial: some pages are not mapped", entry["map"])
        self.assertEqual("2", entry["pages"])

    def test_a_map_of_another_prompt_gives_no_slice(self):
        survey = self.survey()
        plan, _, _ = self.run_map(survey, [cases.good_answer()])
        with mock.patch.object(mapper, "prompt_sha256", return_value="0" * 64):
            self.assertIsNone(use.slice_for(survey, documents(plan), "LS"))

    def test_a_questionnaire_with_no_map_is_named(self):
        survey = self.survey()
        plan, _, _ = self.run_map(survey, [cases.good_answer()])
        listed = documents(plan)
        listed["questionnaires"]["documents"].append(
            {"id": "doc-new", "ref": "X_V01_M/Doc/Questionnaires/new.pdf",
             "sha256": "b" * 64, "pages": 2})
        found = use.slice_for(survey, listed, "LS")
        self.assertEqual(["new.pdf"], found["not_mapped"])

    def test_no_routing_shows_only_when_code_found_no_routing(self):
        survey = self.survey(questionnaires={"plain.pdf": [
            fakes.page("A1. Age?", "1. Under 15", "A2. Sex?", "A3. Married?",
                       "A4. School?", "A5. Work?", "1. Yes", "2. No")]})
        answer = {"documents": [{"file": "plain.pdf", "summary": "A form.",
                                 "sections": {"DEM": fakes.section(
                                     [[1, 1]], (1, "A1."))}}]}
        plan, _, _ = self.run_map(survey, [answer])
        entry = use.slice_for(survey, documents(plan), "DEM")["documents"][0]
        self.assertIs(True, entry["no_routing"])
        # Added (2026-10-07, check round 3): the stored absence is a hint.
        self.assertEqual({"state": "absent", "check": "hint",
                          "source": "code"},
                         self.held(survey, "plain.pdf")["features"]
                         ["skip_rules"])
        # The survey of the other tests prints routing, so it has none.
        other = self.survey("RTE_2024_LFS")
        plan, _, _ = self.run_map(other, [cases.good_answer()])
        entry = use.slice_for(other, documents(plan), "LS")["documents"][0]
        self.assertNotIn("no_routing", entry)

    def test_routing_forms_never_give_no_routing(self):
        # Added (2026-10-07, check round 1). Invented forms that print
        # routing with a bracket, a chevron, a suffix or in words. The real
        # path (prepare, a scripted answer, slice_for) gives no
        # "no_routing" for any of them.
        forms = {"ONE": "1. Yes (A3)", "TWO": "1. Yes [A3]",
                 "TRE": "1. Yes >>A3", "FOR": "1. Yes  A3 (a)",
                 "FIV": "If No, proceed to A3",
                 "SIX": "Si la respuesta es 2, pase a A3"}
        for code, line in forms.items():
            survey = self.survey(f"{code}_2024_LFS", questionnaires={
                "form.pdf": [
                    fakes.page("A1. Did you work?", line, "2. No",
                               "A2. Hours?"),
                    fakes.page("A3. Did you look for work?", "1. Yes",
                               "2. No", "A4. Why?", "A5. Available?")]})
            answer = {"documents": [{"file": "form.pdf", "summary": "A form.",
                                     "sections": {"LS": fakes.section(
                                         [[1, 2]], (1, "A1."))}}]}
            plan, _, _ = self.run_map(survey, [answer])
            entry = use.slice_for(survey, documents(plan), "LS")["documents"][0]
            self.assertNotIn("no_routing", entry, line)

    def test_skip_column_forms_never_give_no_routing(self):
        # Added (2026-10-07, check round 2). A skip column: pypdf gives the
        # target id as a line of its own after the option. The real path
        # (prepare, a scripted answer with no skip rule, slice_for) gives
        # no "no_routing".
        forms = {"SKA": ["2. No", "A3"], "SKB": ["SKIP", "2. No", "A3"],
                 "SKC": ["1. Employee", "A3"]}
        for code, lines in forms.items():
            survey = self.survey(f"{code}_2024_LFS", questionnaires={
                "form.pdf": [
                    fakes.page("A1. Did you work?", "1. Yes", *lines,
                               "A2. Hours?"),
                    fakes.page("A3. Did you look for work?", "1. Yes",
                               "2. No", "A4. Why?", "A5. Available?")]})
            answer = {"documents": [{"file": "form.pdf", "summary": "A form.",
                                     "sections": {"LS": fakes.section(
                                         [[1, 2]], (1, "A1."))}}]}
            plan, _, _ = self.run_map(survey, [answer])
            entry = use.slice_for(survey, documents(plan), "LS")["documents"][0]
            self.assertNotIn("no_routing", entry, lines)

    def test_a_skip_rule_of_the_model_blocks_no_routing(self):
        # Added (2026-10-07, check round 1). Code finds no routing line, but
        # the model quotes a skip rule that code found on the page. The
        # slice gives the fact and no "no_routing".
        pages = [fakes.page("A1. Age?", "1. Under 15", "A2. Sex?",
                            "A3. Married?", "If under 15, end the interview",
                            "A4. School?", "A5. Work?", "1. Yes", "2. No")]
        survey = self.survey(questionnaires={"plain.pdf": pages})
        answer = {"documents": [{"file": "plain.pdf", "summary": "A form.",
                                 "sections": {"DEM": fakes.section(
                                     [[1, 1]], (1, "A1."),
                                     skip=(1, "If under 15, end the "
                                              "interview"))}}]}
        plan, _, _ = self.run_map(survey, [answer])
        held = self.held(survey, "plain.pdf")
        self.assertEqual("absent", held["features"]["skip_rules"]["state"])
        entry = use.slice_for(survey, documents(plan), "DEM")["documents"][0]
        self.assertNotIn("no_routing", entry)
        self.assertIn("If under 15, end the interview",
                      entry["facts"]["skip_rules"])
        # A refuted skip rule does not block it: the same form without the
        # skip rule, and a quote that is not on the page.
        plain = [fakes.page("A1. Age?", "1. Under 15", "A2. Sex?",
                            "A3. Married?", "A4. School?", "A5. Work?",
                            "1. Yes", "2. No")]
        other = self.survey("RFT_2024_LFS", questionnaires={"plain.pdf": plain})
        plan, _, _ = self.run_map(other, [answer] * 3)
        self.assertEqual("refuted", self.held(other, "plain.pdf")["sections"]
                         ["DEM"]["skip_rules"]["check"])
        entry = use.slice_for(other, documents(plan), "DEM")["documents"][0]
        self.assertIs(True, entry["no_routing"])

    def test_a_refuted_anchor_gives_no_pages_in_the_slice(self):
        # Added (2026-10-07, check round 1). The model gives LS pages 2-3
        # with an anchor that is not on page 2, three times. The stored map
        # keeps no range, so the slice gives no pages and no routing pages.
        survey = self.survey()
        bad = cases.wrong_quote_answer()
        plan, _, _ = self.run_map(survey, [bad, bad, bad])
        self.assertEqual([], self.held(survey, "main.pdf")["sections"]["LS"]
                         ["pages"])
        main = use.slice_for(survey, documents(plan), "LS")["documents"][0]
        self.assertNotIn("pages", main)
        self.assertNotIn("routing_pages", main)
        # The checked filter page and facts stay.
        self.assertIn("filter_pages", main)
        self.assertIn("min_age", main["facts"])

    def test_option_forms_never_give_no_coded_options(self):
        # Added (2026-10-07, check round 3). The outline counts only the
        # options "1." and "1)", so code cannot prove that a document
        # prints no code. Invented forms print a code on every option in
        # another form, and "1. Yes" is the control. On the real path
        # (prepare, a scripted answer, slice_for) no slice says "no coded
        # options", each slice keeps its pages and its anchor, and a stored
        # absence is a hint that fits the schema.
        from jsonschema import Draft202012Validator  # noqa: PLC0415

        schema = json.loads(mapper.MAP_SCHEMA_PATH.read_text(encoding="utf-8"))
        forms = {"OPA": ("[1] Yes", "[2] No"), "OPB": ("1 - Yes", "2 - No"),
                 "OPC": ("(1) Yes", "(2) No"), "OPD": ("1 = Yes", "2 = No"),
                 "OPE": ("1 Yes", "2 No"),
                 "OPF": ("Yes ........ 1", "No ......... 2"),
                 "OPG": ("Yes 1     No 2", "Don't know 8"),
                 "OPH": ("1. Yes", "2. No")}
        states = {}
        for code, (first, second) in forms.items():
            survey = self.survey(f"{code}_2024_LFS", questionnaires={
                "form.pdf": [
                    fakes.page("A1. Did you work?", first, second,
                               "A2. Did you have a job?", first, second,
                               "A3. Did you look for work?", first, second),
                    fakes.page("A4. Are you available?", first, second,
                               "A5. Do you want more hours?", first,
                               second)]})
            answer = {"documents": [{"file": "form.pdf", "summary": "A form.",
                                     "sections": {"LS": fakes.section(
                                         [[1, 2]], (1, "A1."))}}]}
            plan, _, _ = self.run_map(survey, [answer])
            held = self.held(survey, "form.pdf")
            lists = held["features"]["code_lists"]
            states[first] = lists["state"]
            if lists["state"] == "absent":
                self.assertEqual("hint", lists["check"], first)
            self.assertEqual([], [error.message for error in
                                  Draft202012Validator(schema).iter_errors(held)],
                             first)
            entry = use.slice_for(survey, documents(plan), "LS")["documents"][0]
            self.assertNotIn("no_coded_options", entry, first)
            self.assertEqual(("1-2", 'p1: "A1."'),
                             (entry["pages"], entry["anchor"]), first)
        # The outline does not know the other forms: their absence is only
        # a hint. The control form gives the options of both pages.
        self.assertEqual("absent", states["[1] Yes"])
        self.assertEqual("absent", states["1 - Yes"])
        self.assertEqual("present", states["1. Yes"])
        self.assertEqual([1, 2], lists["pages"])

    def test_a_geo_form_keeps_its_ids_pages_and_routing_pages(self):
        # Added (2026-10-07, check round 3). The other direction: a form in
        # the GEO shape (dotted ids, and "1." options that end with a
        # target id or "continue") keeps its ids, its pages and its routing
        # pages, and its slice gives no absence of routing or of codes.
        pages = [
            fakes.page("A1. How old are you?", "A2. Sex?", "1. Male",
                       "2. Female"),
            fakes.page("B. Employment", "B1. Did you work last week?",
                       "1. Yes  B3", "2. No  continue",
                       "B2. Did you have a job?", "1. Yes  B3", "2. No  C1"),
            fakes.page("B3. What is your status?", "1. Employee  B12",
                       "2. Own business", "C1. Did you look for work?",
                       "1. Yes", "2. No"),
        ]
        survey = self.survey(questionnaires={"main.pdf": pages})
        answer = {"documents": [{"file": "main.pdf", "summary": "The form.",
                                 "sections": {"LS": fakes.section(
                                     [[2, 3]], (2, "B. Employment"))}}]}
        plan, _, _ = self.run_map(survey, [answer])
        held = self.held(survey, "main.pdf")
        self.assertEqual("letter-dotted", held["outline"]["id_shape"])
        self.assertEqual({"1": ["A1", "A2"], "2": ["B1", "B2"],
                          "3": ["B3", "C1"]}, held["outline"]["ids_by_page"])
        self.assertEqual({"state": "present", "pages": [2, 3],
                          "source": "code"}, held["features"]["skip_rules"])
        entry = use.slice_for(survey, documents(plan), "LS")["documents"][0]
        self.assertEqual("2-3", entry["pages"])
        self.assertEqual('p2: "B. Employment"', entry["anchor"])
        self.assertEqual("2-3", entry["routing_pages"])
        self.assertNotIn("no_routing", entry)
        self.assertNotIn("no_coded_options", entry)


class RecallTests(cases.MapperCase):
    def test_a_find_inside_the_map_has_full_recall(self):
        survey = self.survey()
        plan, _, _ = self.run_map(survey, [cases.good_answer()])
        lines = use.recall_check(survey, documents(plan), "LS", {
            "questions": [question("doc-1", 2), question("doc-1", 3)]},
            source="find:LS")
        self.assertEqual(1, len(lines))
        self.assertEqual((1.0, [], []), (lines[0]["recall"], lines[0]["outside"],
                                         lines[0]["refuted"]))

    def test_a_page_outside_the_map_and_a_contradiction_are_recorded(self):
        survey = self.survey()
        answer = cases.good_answer()
        answer["documents"][0]["sections"]["LS"]["universe"] = None
        answer["documents"][0]["sections"]["LS"]["filter"] = []
        answer["documents"][0]["sections"]["LS"]["not_printed"] = [
            "provided_status", "universe"]
        plan, _, _ = self.run_map(survey, [answer])
        lines = use.recall_check(survey, documents(plan), "LS", {
            "questions": [question("doc-1", 2, universe="People aged 15+"),
                          question("doc-1", 1)],
            "labor_universe": None}, source="find:LS")
        self.assertEqual([1], lines[0]["outside"])
        self.assertEqual(["universe"], lines[0]["refuted"])
        self.assertEqual(0.5, lines[0]["recall"])
        main = use.slice_for(survey, documents(plan), "LS")["documents"][0]
        # The contradicted hint leaves the slice, and the earlier find's
        # page is named.
        self.assertEqual(["provided_status"], main["not_printed"])
        self.assertIn("also cited pages 1", main["earlier_find"])
        self.assertEqual(2, len(use.recall_lines(store.folder_for(survey))))

    def test_a_find_in_a_document_with_no_section_refutes_the_hint(self):
        survey = self.survey()
        plan, _, _ = self.run_map(survey, [cases.good_answer()])
        lines = use.recall_check(survey, documents(plan), "LS", {
            "questions": [question("doc-2", 1)]}, source="find:LS")
        self.assertEqual(["no_questions"], lines[0]["refuted"])
        roster = use.slice_for(survey, documents(plan), "LS")["documents"][1]
        self.assertNotIn("questions", roster)

    def test_a_find_with_routing_refutes_a_code_absence(self):
        survey = self.survey(questionnaires={"plain.pdf": [
            fakes.page("A1. Age?", "1. Under 15", "A2. Sex?", "A3. Married?",
                       "A4. School?", "A5. Work?", "1. Yes", "2. No")]})
        answer = {"documents": [{"file": "plain.pdf", "summary": "A form.",
                                 "sections": {"DEM": fakes.section(
                                     [[1, 1]], (1, "A1."))}}]}
        plan, _, _ = self.run_map(survey, [answer])
        lines = use.recall_check(survey, documents(plan), "DEM", {
            "questions": [question("doc-1", 1, routing="If under 15, end")]},
            source="find:DEM")
        self.assertEqual(["no_routing"], lines[0]["refuted"])
        entry = use.slice_for(survey, documents(plan), "DEM")["documents"][0]
        self.assertNotIn("no_routing", entry)

    def test_no_map_writes_no_recall_line(self):
        survey = self.survey()
        plan = mapper.prepare(survey, copy_from_siblings=False)
        self.assertEqual([], use.recall_check(
            survey, documents(plan), "LS",
            {"questions": [question("doc-1", 2)]}, source="find:LS"))
        self.assertEqual([], store.read_lines(plan.folder, store.RECALL))


if __name__ == "__main__":
    unittest.main()
