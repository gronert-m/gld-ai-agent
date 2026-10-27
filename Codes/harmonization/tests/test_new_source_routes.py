"""The new-source routes of the reuse plan (2026-10-27).

Added (2026-10-27, from the comparison to the run). A new_opportunity or
better_source finding of the reuse assessment that names a GLD variable
sends that variable to Fill with the new column among its assessed sources
(compare_plan.apply_assessment, reuse_cards.assessed_find). Such a variable
never gets a code card, and its plan entry holds new_source true. When prep
did not assemble the column, the flag line of the run shows, and the
variable goes to Find. The same rule holds for a variable with the route
unavailable or unresolved. A variable with no such finding keeps its code
card.

Every survey, column, code and finding here is invented. A scripted runner
answers every session, so no model call and no network call happen. Each
rule is tested in both directions.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import compare_plan  # noqa: E402
import reuse_cards  # noqa: E402
import test_compare_plan  # noqa: E402
import test_reuse_assessment_flow as flow  # noqa: E402
from test_reuse_cards import URBAN, SUBNATID1, ReuseCase  # noqa: E402
from test_section_run import Script  # noqa: E402

NEW = "SettlementType"


class ThePlanTests(test_compare_plan.PlanCase):
    """apply_assessment on the gold pair of compare_fixtures, where urban
    has a code card that passes the fidelity gate."""

    gold_pair = flow.AssessedPlanTests.gold_pair
    assessment = flow.AssessedPlanTests.assessment

    def finding(self, result, disposition, affected=("urban",), route="reuse",
                variable="urban"):
        assessment = self.assessment(result, variable=variable, route=route)
        assessment["new_source_review"] = [{
            "source": {"dataset": "person_2031.dta", "variable": NEW},
            "disposition": disposition, "affected_variables": list(affected),
            "reason": "Invented reason.", "evidence": []}]
        return assessment

    def entry(self, result, variable="urban"):
        return next(row for row in result.variables if row["variable"] == variable)

    def test_a_new_opportunity_or_a_better_source_sends_the_variable_to_fill(self):
        for disposition in compare_plan.NEW_SOURCE_DISPOSITIONS:
            with self.subTest(disposition=disposition):
                result = self.gold_pair()
                self.assertEqual("code", self.entry(result)["card"]["source"])
                compare_plan.apply_assessment(result, self.finding(result, disposition),
                                              packet={"_input_files": []})
                entry = self.entry(result)
                self.assertEqual(("agent", "fill", True, "reuse"),
                                 (entry["card"]["source"], entry["execution_route"],
                                  entry["new_source"], entry["class"]))
                self.assertIn(NEW, entry["card"]["why"])
                self.assertEqual(NEW, entry["assessment"]["new_sources"][0]["source"]["variable"])

    def test_a_variable_with_no_finding_keeps_its_code_card(self):
        result = self.gold_pair()
        compare_plan.apply_assessment(result, self.assessment(result),
                                      packet={"_input_files": []})
        entry = self.entry(result)
        self.assertEqual(("code", "code"), (entry["card"]["source"], entry["execution_route"]))
        self.assertNotIn("new_source", entry)

    def test_another_disposition_keeps_the_code_card(self):
        for disposition in ("renamed_source", "affects_existing", "no_action", "unresolved"):
            with self.subTest(disposition=disposition):
                result = self.gold_pair()
                compare_plan.apply_assessment(result, self.finding(result, disposition),
                                              packet={"_input_files": []})
                entry = self.entry(result)
                self.assertEqual("code", entry["card"]["source"])
                self.assertNotIn("new_source", entry)

    def test_a_finding_of_another_variable_keeps_the_code_card(self):
        result = self.gold_pair()
        compare_plan.apply_assessment(
            result, self.finding(result, "new_opportunity", affected=("male",)),
            packet={"_input_files": []})
        self.assertEqual("code", self.entry(result)["card"]["source"])
        self.assertNotIn("new_source", self.entry(result))
        self.assertIs(True, self.entry(result, "male")["new_source"])

    def test_an_unavailable_or_unresolved_variable_goes_to_fill(self):
        for route in ("unavailable", "unresolved"):
            with self.subTest(route=route):
                result = self.gold_pair()
                compare_plan.apply_assessment(
                    result, self.finding(result, "new_opportunity", route=route),
                    packet={"_input_files": []})
                entry = self.entry(result)
                self.assertEqual(("fill", "review", True, "agent"),
                                 (entry["execution_route"], entry["class"],
                                  entry["new_source"], entry["card"]["source"]))
                self.assertIn(f"The new source column {NEW} may code this variable, so "
                              "Fill gets it as a source.", entry["assessment"]["flags"])
        # The other direction: with no finding, the route stays, and no Fill
        # runs for it.
        result = self.gold_pair()
        compare_plan.apply_assessment(result, self.assessment(result, route="unavailable"),
                                      packet={"_input_files": []})
        self.assertEqual("unavailable", self.entry(result)["execution_route"])
        self.assertNotIn("new_source", self.entry(result))

    def test_the_new_columns_of_a_decision(self):
        found = {"new_sources": [
            {"source": {"dataset": "a.dta", "variable": "X"}, "disposition": "new_opportunity"},
            {"source": {"dataset": "a.dta", "variable": "X"}, "disposition": "better_source"},
            {"source": {"dataset": "a.dta", "variable": "Y"}, "disposition": "no_action"},
            {"source": {"dataset": "a.dta"}, "disposition": "better_source"}]}
        self.assertEqual([{"dataset": "a.dta", "variable": "X"}],
                         compare_plan.new_columns(found))
        self.assertEqual([], compare_plan.new_columns({}))


class TheRunTests(ReuseCase):
    """The GEO section run of test_reuse_cards with an assessed plan."""

    assessed = flow.AssessmentFlowTests.assessed
    write_assessed = flow.AssessmentFlowTests.write_assessed

    def marked(self, column):
        entry = self.assessed(URBAN)
        entry["new_source"] = True
        entry["assessment"]["new_sources"] = [{
            "source": {"dataset": self.raw.relative_to(self.root).as_posix(),
                       "variable": column},
            "disposition": "new_opportunity", "reason": "Invented reason."}]
        return entry

    def test_fill_gets_the_new_column_with_the_assessed_sources(self):
        self.write_assessed(self.assessed(SUBNATID1), self.marked("Region"))
        script = Script()
        code, lines, _held = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["section_fill_task"], [item["kind"] for item in script.sessions])
        shortlist = script.sessions[0]["opening"]["evidence"]["shortlist"]
        self.assertEqual(["Urban_Rural", "Region"], shortlist["urban"]["columns"])
        self.assertEqual(["Region"], shortlist["subnatid1"]["columns"])

    def test_a_column_that_prep_did_not_assemble_goes_to_find(self):
        self.write_assessed(self.assessed(SUBNATID1), self.marked("Settlement_new"))
        script = Script()
        code, lines, _held = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("urban: Find will check its source because the assessed source "
                      "Settlement_new is no longer in the source inventory.", text)
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item["kind"] for item in script.sessions])
        self.assertEqual(["urban"], [item["variable"] for item in
                                     script.sessions[0]["opening"]["section_brief"]])

    def test_an_entry_with_no_new_source_mark_keeps_its_sources(self):
        # The other direction: the same finding with no new_source mark (a
        # plan of before) adds no column.
        entry = self.marked("Region")
        del entry["new_source"]
        self.write_assessed(self.assessed(SUBNATID1), entry)
        script = Script()
        code, lines, _held = self.run_geo(script, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        shortlist = script.sessions[0]["opening"]["evidence"]["shortlist"]
        self.assertEqual(["Urban_Rural"], shortlist["urban"]["columns"])

    def test_the_assessed_find_of_an_unavailable_route(self):
        entry = self.marked("Region")
        entry["assessment"]["route"] = "unavailable"
        entry["assessment"]["source_alignments"] = []
        entry["execution_route"] = "fill"
        self.write_assessed(entry)
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNotNone(plan, problem)
        found, refused = reuse_cards.assessed_find(
            self.survey, SimpleNamespace(available_columns=["Region"]), plan, ["urban"])
        self.assertEqual([], refused)
        self.assertEqual(["Region"], found["shortlist"]["urban"]["columns"])
        found, refused = reuse_cards.assessed_find(
            self.survey, SimpleNamespace(available_columns=[]), plan, ["urban"])
        self.assertEqual(["urban"], [name for name, _reason in refused])
        self.assertNotIn("urban", found["shortlist"])
