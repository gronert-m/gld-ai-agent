"""Tests of the map slice and the free recall check (docmap_use).

Added (2026-10-06, document map). Both directions: a survey with no stored
map, or with outline-only maps, gets no slice; a mapped survey gets the
pages and facts of the agent, and a refuted claim is left out. The recall
check records the pages that a find cited outside the map and each absence
that the find contradicts, and the slice then leaves those out. The texts
are invented.
"""
from __future__ import annotations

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

    def test_no_routing_shows_only_when_code_checked_it(self):
        survey = self.survey(questionnaires={"plain.pdf": [
            fakes.page("A1. Age?", "1. Under 15", "A2. Sex?", "A3. Married?",
                       "A4. School?", "A5. Work?", "1. Yes", "2. No")]})
        answer = {"documents": [{"file": "plain.pdf", "summary": "A form.",
                                 "sections": {"DEM": fakes.section(
                                     [[1, 1]], (1, "A1."))}}]}
        plan, _, _ = self.run_map(survey, [answer])
        entry = use.slice_for(survey, documents(plan), "DEM")["documents"][0]
        self.assertIs(True, entry["no_routing"])
        # The survey of the other tests prints routing, so it has none.
        other = self.survey("RTE_2024_LFS")
        plan, _, _ = self.run_map(other, [cases.good_answer()])
        entry = use.slice_for(other, documents(plan), "LS")["documents"][0]
        self.assertNotIn("no_routing", entry)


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
        self.assertEqual(1, len(use.recall_lines(store.folder_for(survey))))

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
