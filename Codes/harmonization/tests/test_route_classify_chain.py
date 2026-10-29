"""Classify first, and a chain from the data (2026-10-04, additions C and D).

Addition C. Owner, 2026-10-04: "The routes -- it should first classify if
this is a multi-varianle of multi-qeuestion resopnse rather than making all
responses assumed to be multi-variable because the currentset up might
work".

Addition D. Owner, 2026-10-04: "if no questionnaire, then it should imply
the route based on the missing, or near missing responses (bec some people
might be responding by mistake that can be judged by reason) in the
variables...", and on the decision order: "it should just be reading off
the file names in Doc/Questionnaires, not digging deep into the files
right? ... then if no quesitonnaire, it should just quickly inspect the
codebook to see if skip patterns are shown and if not, it should start
looking into the data".

The fills go through the real fill session, the real transport and the real
checks, with scripted runners: no model call and no network call. Every
survey, file, question, column, code, count and label is invented. Each
rule is tested in both directions: the check stops the fault, and correct
work gets through.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import route_chain  # noqa: E402
import route_fixtures as rf  # noqa: E402
import run_fixtures as run_fx  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_category_routes as routes_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
from test_document_access import make_pdf  # noqa: E402
from test_questionnaire_log import DDI_SENTINEL, ddi_xml  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402

SEVERAL = {"kind": "several questions", "chain": "questionnaire",
           "reason": "urban needs R1 and U1: U1 is asked only in regions 1 and 2."}
ONE = {"kind": "one question", "reason": "U1 alone gives urban."}


# ---------------------------------------------------------------------------
# invented proposals
# ---------------------------------------------------------------------------


def urban_question(qid, text, options, page=2):
    question = rf.question(qid, text, options, page=page)
    question["document_id"] = "labor-form"
    return question


def urban_routes(*, data=False, typed_count=False) -> dict:
    """urban from R1 (Region) and U1 (Urban_Rural). With ``data``, the
    routes have the chain source data: U1 is asked if Region is 1 or 2."""
    proposal = base("urban")
    proposal["sources"] = [source("Region"), source("Urban_Rural")]
    proposal["questions"] = [
        urban_question("R1", "In which region do you live?",
                       ((1, "Alpha"), (2, "Beta"), (3, "Gamma")), page=1),
        urban_question("U1", "What type of place is this?",
                       ((1, "Urban"), (2, "Rural")))]
    proposal["bindings"] = [rf.binding("R1", "Region", (1, 2, 3)),
                            rf.binding("U1", "Urban_Rural", (1, 2))]
    routes = [rf.route(1, "urban", rf.test("R1", [1, 2]), rf.test("U1", 1)),
              rf.route(0, "rural", rf.test("R1", [1, 2]), rf.test("U1", 2))]
    for item in routes:
        item["assign"]["variable"] = "urban"
        if data:
            item["chain_source"] = "data"
            item["data_steps"] = [{
                "question": "U1", "given": "R1", "asked_if": [1, 2],
                "reason": "U1 is blank for the people of region 3."}]
            if typed_count:
                item["data_steps"][0]["rows"] = 120
    proposal["construction"] = {
        "strategy": "multi_question_construction", "routes": routes,
        "assignment_policy": "first_conclusive_route",
        "otherwise": "unresolved_missing", "unknown_conditions": "preserve_unknown",
        "evidence_refs": ["e1"],
        "explanation": "The first route that is true gives the value."}
    return proposal


def geo_columns(region_three_answered: int) -> dict:
    """Invented GEO rows: 50 in region 1, 30 in region 2 and 20 in region
    3. Urban_Rural is answered in regions 1 and 2, and by
    ``region_three_answered`` people of region 3."""
    region = [1.0] * 50 + [2.0] * 30 + [3.0] * 20
    urban = [1.0, 2.0] * 40 + [1.0] * region_three_answered \
        + [float("nan")] * (20 - region_three_answered)
    return {"hhid": [float(item) for item in range(100)], "pid": [1.0] * 100,
            "Region": region, "Urban_Rural": urban,
            "district_name": ["Other place"] * 100, "income": [1.0] * 100}


def data_chain_proposal(*, printed_e2=False) -> dict:
    """The educat7 routes of the mockup with a chain from the data: no
    question prints a filter, and E2 and E3 are asked if e1 = 1. With
    ``printed_e2`` the questionnaire prints the filter of E2 (a mixed
    chain), so only E3 is a data step."""
    proposal = rf.educat7_routes()
    for question in proposal["questions"]:
        if not (printed_e2 and question["id"] == "E2"):
            question["applies_if"] = {"always": True}
            question["routing"] = None
    for route in proposal["construction"]["routes"]:
        steps = route_chain.chain_steps(route)
        if printed_e2:
            steps = [key for key in steps if key != "E2"]
        if steps:
            route["chain_source"] = "data"
            route["data_steps"] = [{
                "question": key, "given": "E1", "asked_if": [1],
                "reason": f"{key} is blank when E1 is not Yes."} for key in steps]
    return proposal


def step_rows(inside: int, inside_answered: int, outside: int,
              outside_answered: int, blank: int = 0) -> dict:
    """Invented e1 and e3 rows: ``inside`` people with e1 = 1, of whom
    ``inside_answered`` answered e3, and ``outside`` people with e1 = 2, of
    whom ``outside_answered`` answered e3. e2 follows e3."""
    nan = float("nan")
    e1 = [1.0] * inside + [2.0] * outside + [nan] * blank
    e3 = ([1.0] * inside_answered + [nan] * (inside - inside_answered)
          + [2.0] * outside_answered + [nan] * (outside - outside_answered)
          + [nan] * blank)
    return {"e1": e1, "e2": [1.0 if value == value else nan for value in e3],
            "e3": e3}


def step_of(records, route, step):
    return next(item for item in records
                if item["route"] == route and item["step"] == step)


# ---------------------------------------------------------------------------
# Addition C: the find field
# ---------------------------------------------------------------------------


class FindFieldTests(unittest.TestCase):
    """The classification is a field of the find submission."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.build = geo.write_geo_payload(self)

    def find(self, classification):
        find = geo.good_find()
        if classification is not None:
            find["shortlist"]["urban"]["classification"] = classification
        return find

    def run_find(self, find):
        runners: list = []
        return qx.find_or_load(self.root, self.build, section="GEO",
                               runner_factory=geo.factory(
                                   runners, [[(qx.FIND_TOOL, find)]])), runners

    def test_the_find_field_is_saved_and_read_on_a_rerun(self):
        found, runners = self.run_find(self.find(SEVERAL))
        self.assertEqual(1, len(runners))
        self.assertEqual(SEVERAL, found["shortlist"]["urban"]["classification"])
        # The rerun reads the saved find with no request.
        again = qx.find_or_load(self.root, self.build, section="GEO",
                                runner_factory=mock.Mock(
                                    side_effect=AssertionError("paid")))
        self.assertEqual(SEVERAL, again["shortlist"]["urban"]["classification"])
        self.assertEqual(again, qx.load_saved_find(self.root, self.build,
                                                   section="GEO"))
        self.assertEqual({"kind": "several questions", "questions": ["Q11"],
                          "reason": SEVERAL["reason"], "chain": "questionnaire"},
                         route_chain.classification_of(again, "urban"))
        # The fill evidence carries the field to the fill.
        shared = json.loads(Path(self.build.shared_path).read_text())
        evidence = section_session.trim_evidence(
            shared, geo.geo_categories(), again, ["urban"])
        self.assertEqual(SEVERAL, evidence["shortlist"]["urban"]["classification"])

    def test_a_find_with_no_field_is_valid_and_means_one_question(self):
        found, _runners = self.run_find(self.find(None))
        self.assertNotIn("classification", found["shortlist"]["urban"])
        self.assertEqual("one question",
                         route_chain.classification_of(found, "urban")["kind"])

    def test_a_bad_classification_is_refused(self):
        schema = qx.find_schema({name: output_schema(name) for name in geo.GEO},
                                geo.GEO)
        bad = self.find({"kind": "two questions", "reason": "Invented."})
        errors = qx.validate_find(bad, schema, {"labor-form": 2},
                                  [column["variable"] for column in geo.geo_columns()],
                                  geo.GEO)
        self.assertTrue(any("/shortlist/urban/classification/kind" in item
                            for item in errors), errors)
        good = self.find(SEVERAL)
        self.assertEqual([], qx.validate_find(
            good, schema, {"labor-form": 2},
            [column["variable"] for column in geo.geo_columns()], geo.GEO))


class LsFindTests(run_fx.RunCase):
    def test_the_ls_find_from_the_extract_carries_the_classification(self):
        build = section_run._load_or_build_payload(self.survey, section="LS")
        shared = json.loads(Path(build.shared_path).read_text(encoding="utf-8"))
        document = shared["questionnaires"]["documents"][0]["id"]
        found = qx.find_from_extract(self.survey, build, run_fx.extract(document),
                                     section="LS", extract_revision="1" * 64)
        # CHANGED (option B): lstatus is a route variable of the normal LS
        # fill now, so the find from the extract gives it several questions
        # with the route reason. The owner asked to "move lstatus onto the
        # normal LS fill with the coming routes". The other LS variables keep
        # one question.
        for variable, entry in found["shortlist"].items():
            with self.subTest(variable=variable):
                expected = ({"kind": "several questions",
                             "reason": qx.EXTRACT_ROUTE_REASON}
                            if variable == "lstatus" else
                            {"kind": "one question",
                             "reason": qx.EXTRACT_FIND_REASON})
                self.assertEqual(expected, entry["classification"])
        # The saved LS find loads again with the field, and it is valid.
        self.assertEqual(found, qx.load_saved_find(self.survey, build,
                                                   section="LS"))


# ---------------------------------------------------------------------------
# Addition C: the fill check, through the real fill session
# ---------------------------------------------------------------------------


class FillCase(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.build = geo.write_geo_payload(self)
        self.count = 0

    def fill(self, classification, requests, *, columns=None):
        """One urban fill. ``requests`` is a list of lists of tool calls."""
        find = geo.good_find()
        find["questions"].append(urban_question(
            "U1", "What type of place is this?", ((1, "Urban"), (2, "Rural"))))
        find["shortlist"]["urban"] = {"columns": ["Urban_Rural", "Region"],
                                      "question_ids": ["Q11", "U1"]}
        if classification is not None:
            find["shortlist"]["urban"]["classification"] = classification
        self.runners: list = []
        self.count += 1
        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["urban"],
            find=find, batch_id=f"b{self.count}",
            runner_factory=geo.factory(self.runners, requests),
            column_loader=(lambda: columns) if columns is not None else None)
        return result

    def replies(self):
        return [reply for request in self.runners[0].replies for reply in request]

    @staticmethod
    def repair(patch):
        return ("repair_variable_proposal",
                {"variable": "urban", "base_revision": 1, "patch": patch})


class ClassifyFillTests(FillCase):
    def test_a_one_question_variable_gets_a_recode_and_no_route(self):
        result = self.fill(ONE, [[geo.call("urban", geo.urban_recode())]])
        self.assertIn("urban", result.accepted)
        proposal = result.accepted["urban"].proposal
        self.assertEqual("recode_or_standardize", proposal["construction"]["strategy"])
        self.assertEqual("accepted", self.replies()[0]["status"])

    # CHANGED (2026-10-27, check audit): the test asserted that routes for a
    # "one question" variable are refused with RouteRuleError and repaired
    # into a recode. The audit made the rule a flag of the card (item PC-10,
    # owner: "checks flag, never block"), so the test now asserts that the
    # routes are accepted at once with one flag limitation. The test of a
    # "several questions" variable asserts the other direction: no flag.
    def test_a_route_for_a_one_question_variable_is_accepted_with_a_flag(self):
        result = self.fill(ONE, [[geo.call("urban", urban_routes())]])
        (first,) = self.replies()
        self.assertEqual("accepted", first["status"])
        proposal = result.accepted["urban"].proposal
        self.assertEqual("multi_question_construction",
                         proposal["construction"]["strategy"])
        self.assertEqual([{"affected_refs": [], "issue": (
            "The find marked urban as one question, but the proposal uses routes."),
            "needed_evidence": catalog.FILL_FLAG_EVIDENCE}],
            [item for item in proposal["limitations"]
             if item["needed_evidence"] == catalog.FILL_FLAG_EVIDENCE])

    def test_no_classification_means_one_question(self):
        result = self.fill(None, [[geo.call("urban", urban_routes())]])
        self.assertEqual("accepted", self.replies()[0]["status"])
        self.assertIn("The find marked urban as one question, but the proposal "
                      "uses routes.", [item["issue"] for item in
                                       result.accepted["urban"].proposal["limitations"]])

    def test_a_several_question_variable_gets_routes(self):
        result = self.fill(SEVERAL, [[geo.call("urban", urban_routes())]])
        self.assertEqual("accepted", self.replies()[0]["status"])
        proposal = result.accepted["urban"].proposal
        self.assertEqual("multi_question_construction",
                         proposal["construction"]["strategy"])
        # No flag of the fill on a route that the find allows.
        self.assertEqual([], [item for item in proposal["limitations"]
                              if item["needed_evidence"]
                              == catalog.FILL_FLAG_EVIDENCE])

    def test_the_person_can_change_the_classification(self):
        # In the [s] conversation the person's message is the basis.
        proposal = urban_routes()
        self.assertIsNotNone(route_chain.classification_problem(
            proposal, "one question"))
        self.assertIsNone(route_chain.classification_problem(
            proposal, "one question", person_basis=True))
        find = {"questions": [], "shortlist": {"urban": {
            "columns": ["Urban_Rural"], "question_ids": [], "classification": ONE}}}
        record = route_chain.classification_record(
            find, "urban", proposal, "20261004-101010-000000-GEO-talk-abcd1234-urban")
        self.assertEqual(("several questions", "person"),
                         (record["kind"], record["by"]))
        # The other direction: a fill attempt keeps the kind of the find.
        record = route_chain.classification_record(
            find, "urban", proposal, "b1-urban")
        self.assertEqual(("one question", "find"), (record["kind"], record["by"]))
        prompt = (HERE.parent / "prompts" / "card-conversation.md").read_text()
        self.assertIn("When the person asks to change the classification", prompt)


# ---------------------------------------------------------------------------
# Addition C: the card
# ---------------------------------------------------------------------------


def educat7_recode() -> dict:
    proposal = rf.educat7_routes()
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "e3",
        "mapping": [{"source_codes": [code], "target": code + 1,
                     "evidence_refs": ["e1"]} for code in (1, 2, 3, 4, 5)],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "The level of E3 alone."}
    return proposal


def with_classification(kind, by="find"):
    record = {"kind": kind, "questions": ["E1", "E2", "E3"],
              "reason": "educat7 needs E1, E2 and E3.", "by": by}

    def change(display):
        return {**display, "classification": record}
    return change


class ClassifyCardTests(routes_tests.RouteCase):
    FLAG = "the find named 3 questions (E1, E2, E3); the proposal uses 1"

    def text(self, proposal, kind, by="find"):
        root = self.attempt(proposal, routes_tests.mockup_rows(),
                            display=with_classification(kind, by))
        return "\n".join(self.card(root)), root

    def test_a_recode_for_a_several_question_variable_gets_the_flag(self):
        text, root = self.text(educat7_recode(), "several questions")
        self.assertIn("built from 3 questions (E1, E2, E3)", text)
        self.assertIn(self.FLAG, text)
        saved = json.loads((root / "result.json").read_text())
        self.assertEqual("several questions",
                         saved["diagnostics"]["classification"]["kind"])
        # A flag reads like a review: the person can still approve.
        self.assertIn("Ready for your decision", text)

    def test_routes_for_a_several_question_variable_get_no_flag(self):
        text, _root = self.text(routes_tests.mockup_proposal(), "several questions")
        self.assertIn("WHAT", text)
        self.assertIn("built from 3 questions (E1, E2, E3)", text)
        self.assertNotIn("the proposal uses", text)

    def test_a_one_question_variable_shows_no_line(self):
        text, _root = self.text(educat7_recode(), "one question")
        self.assertNotIn("built from", text)
        self.assertNotIn("the proposal uses", text)

    def test_a_change_by_the_person_is_named(self):
        text, _root = self.text(routes_tests.mockup_proposal(), "several questions",
                                by="person")
        self.assertIn("built from 3 questions (E1, E2, E3), as you asked in the "
                      "conversation", text)

    def test_a_bad_classification_cannot_be_saved(self):
        def bad(display):
            return {**display, "classification": {
                "kind": "two questions", "questions": [], "reason": None,
                "by": "find"}}
        with self.assertRaises(review.ProposalReviewError):
            self.attempt(educat7_recode(), routes_tests.mockup_rows(), display=bad)


class ClassifyRunTests(unittest.TestCase):
    """The whole GEO run: the find marks urban "several questions", the fill
    sends the recode, and the card of the run shows the line and the flag.
    A rerun reads the saved find again with no request."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.script = run_tests.Script()

        def find(opening):
            document = opening["questionnaires"][0]["document_id"]
            found = geo.good_find(document)
            found["shortlist"]["urban"]["question_ids"] = ["Q10", "Q11"]
            found["shortlist"]["urban"]["classification"] = SEVERAL
            return [("submit_section_find", found)]

        self.script.find_calls = find

    def test_the_run_reads_the_find_field_and_a_rerun_reads_it_again(self):
        case = self.case
        code, lines = case.front_door(self.script, "yes", "a", None)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("built from 2 questions (Q10, Q11)", text)
        self.assertIn("the find named 2 questions (Q10, Q11); the proposal uses 1",
                      text)
        result = json.loads((case.current("urban") / "result.json").read_text())
        self.assertEqual({"kind": "several questions", "questions": ["Q10", "Q11"],
                          "reason": SEVERAL["reason"], "by": "find"},
                         result["diagnostics"]["classification"])
        # subnatid1 is no category variable, so it has no classification.
        first = json.loads((case.current("subnatid1") / "result.json").read_text())
        self.assertNotIn("classification", first["diagnostics"])
        # The rerun makes no request, and the card shows the line again.
        code, lines = case.run_section(None, None)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("built from 2 questions (Q10, Q11)", text)
        saved = qx.load_saved_find(case.survey, case.payload(), section="GEO")
        self.assertEqual(SEVERAL, saved["shortlist"]["urban"]["classification"])


# ---------------------------------------------------------------------------
# Addition D: the counts of a step
# ---------------------------------------------------------------------------


class StepCountTests(unittest.TestCase):
    def test_a_clean_skip(self):
        records = route_chain.step_counts(data_chain_proposal(),
                                          step_rows(10, 10, 10, 0))
        step = step_of(records, 4, 1)
        self.assertEqual("skip", step["status"])
        self.assertEqual([{"answer": 1, "rows": 10, "answered": 10, "percent": 100.0},
                          {"answer": 2, "rows": 10, "answered": 0, "percent": 0.0}],
                         step["answers"])
        self.assertEqual((10, 0), (step["outside_rows"], step["answered_anyway"]))

    def test_a_near_skip_counts_the_people_who_answered_anyway(self):
        records = route_chain.step_counts(data_chain_proposal(),
                                          step_rows(1000, 996, 1000, 2))
        step = step_of(records, 4, 1)
        self.assertEqual("skip", step["status"])
        self.assertEqual([99.6, 0.2], [item["percent"] for item in step["answers"]])
        self.assertEqual((1000, 2), (step["outside_rows"], step["answered_anyway"]))

    # CHANGED (2026-10-27, check audit): the test asserted the refusal
    # "Data step 1 of route 4 is refused: ... above 2%" of step_problems. The
    # audit removed the refusal (item PC-03, owner: "checks flag, never
    # block"); the card flags the step (DataChainCardTests). The count and
    # the limit of 2% stay, in both directions.
    def test_a_step_above_two_percent_is_counted_above(self):
        rows = step_rows(100, 100, 100, 3)
        step = step_of(route_chain.step_counts(data_chain_proposal(), rows), 4, 1)
        self.assertEqual("above", step["status"])
        self.assertFalse(hasattr(route_chain, "step_problems"))
        # At the limit the step passes: 2 of 100 is 2%.
        self.assertEqual("skip", step_of(route_chain.step_counts(
            data_chain_proposal(), step_rows(100, 100, 100, 2)), 4, 1)["status"])

    def test_a_no_skip_step_with_a_reason_is_accepted(self):
        proposal = data_chain_proposal()
        for route in proposal["construction"]["routes"]:
            for step in route.get("data_steps") or []:
                step["no_skip"] = True
                step["reason"] = "E3 is asked of everyone; a few skip it by mistake."
        rows = step_rows(100, 100, 100, 40)
        self.assertEqual("no_skip", step_of(route_chain.step_counts(
            proposal, rows), 4, 1)["status"])

    def test_the_skip_pattern_counts_blank_and_missing_codes(self):
        counted = route_chain.skip_pattern(
            [1, None, 9, 2, None], [1, 1, 2, None, 2], question_missing=[9])
        self.assertEqual({"rows": 5, "answers": [
            {"answer": 1, "rows": 2, "answered": 1, "percent": 50.0},
            {"answer": 2, "rows": 2, "answered": 0, "percent": 0.0},
            {"answer": None, "rows": 1, "answered": 1, "percent": 100.0}]}, counted)


class StepShapeTests(unittest.TestCase):
    # CHANGED (2026-10-27, check audit): the test asserted the refusal "A
    # data step needs asked_if or no_skip". The audit removed it and the
    # refusal of a data step with no matched binding (item PC-03, owner:
    # "checks flag, never block"): a data step changes no value. Both now
    # pass, and the card flags the step. The refusals of an unknown question
    # and of a data chain with no step stay, in both directions.
    def test_a_data_step_with_no_rule_or_no_binding_passes(self):
        schema = output_schema("educat7")
        proposal = data_chain_proposal()
        catalog.validate_proposal(proposal, output_schema=schema)
        no_rule = copy.deepcopy(proposal)
        del no_rule["construction"]["routes"][1]["data_steps"][0]["asked_if"]
        catalog.validate_proposal(no_rule, output_schema=schema)
        # A step question whose binding is not matched: the question stays
        # in the routes, so the binding rule of the data condition reports
        # it, and the data step itself gets no refusal.
        unbound = copy.deepcopy(proposal)
        question = unbound["construction"]["routes"][1]["data_steps"][0]["question"]
        for binding in unbound["bindings"]:
            if binding["question_id"] == question:
                binding["status"] = "uncertain"
        found = catalog.validate_proposal(unbound, output_schema=schema)
        self.assertIn(question, found["question_inputs_without_confirmed_bindings"])
        unknown = copy.deepcopy(proposal)
        unknown["construction"]["routes"][1]["data_steps"][0]["given"] = "E9"
        with self.assertRaisesRegex(catalog.ProposalReferenceError,
                                    "unknown question"):
            catalog.validate_proposal(unknown, output_schema=schema)
        no_steps = copy.deepcopy(proposal)
        del no_steps["construction"]["routes"][1]["data_steps"]
        with self.assertRaisesRegex(catalog.ProposalReferenceError,
                                    "needs data_steps"):
            catalog.validate_proposal(no_steps, output_schema=schema)

    def test_lstatus_gets_the_data_chain(self):
        # CHANGED (option B): the lstatus routes take the data chain now. The
        # owner said: "if no questionnaire, then it should imply the route
        # based on the missing, or near missing responses ... in the
        # variables". Before, this test asserted that lstatus had no
        # chain_source and no data_step.
        route = output_schema("lstatus")["$defs"]["route"]["properties"]
        self.assertEqual(["questionnaire", "data"],
                         route["chain_source"]["enum"])
        self.assertIn("data_steps", route)
        self.assertIn("data_step", output_schema("lstatus")["$defs"])


class DataStepFillTests(FillCase):
    # CHANGED (2026-10-27, check audit): the test asserted that a step above
    # 2% is refused and that no_skip repairs it. The audit removed the
    # refusal (item PC-03, owner: "checks flag, never block"), so the fill
    # accepts the step at once and the card flags it (DataChainCardTests).
    def test_a_step_above_two_percent_is_accepted_at_once(self):
        result = self.fill(SEVERAL, [
            [geo.call("urban", urban_routes(data=True))]],
            columns=geo_columns(region_three_answered=5))
        (first,) = self.replies()
        self.assertEqual("accepted", first["status"])
        self.assertIn("urban", result.accepted)
        self.assertEqual([], [item for item in
                              result.accepted["urban"].proposal["limitations"]
                              if item["needed_evidence"] == catalog.FILL_FLAG_EVIDENCE])

    def test_a_clean_step_is_accepted(self):
        self.fill(SEVERAL, [[geo.call("urban", urban_routes(data=True))]],
                  columns=geo_columns(region_three_answered=0))
        self.assertEqual("accepted", self.replies()[0]["status"])

    def test_a_typed_count_is_refused(self):
        self.fill(SEVERAL, [[geo.call("urban", urban_routes(data=True,
                                                            typed_count=True))]],
                  columns=geo_columns(region_three_answered=0))
        first = self.replies()[0]
        self.assertEqual("repair_required", first["status"])
        self.assertTrue(any(location.startswith(
            "/construction/routes/0/data_steps/0") for location in first["locations"]),
            first)

    def test_skip_pattern_gives_counts_and_refuses_a_column_with_no_codes(self):
        calls = [("skip_pattern", {"question": "Urban_Rural", "given": "Region"}),
                 ("skip_pattern", {"question": "Urban_Rural", "given": "income"}),
                 geo.call("urban", urban_routes(data=True))]
        self.fill(SEVERAL, [calls], columns=geo_columns(region_three_answered=0))
        counted, refused, accepted = self.replies()
        self.assertEqual({"question": "Urban_Rural", "given": "Region", "rows": 100,
                          "answers": [
                              {"answer": 1, "rows": 50, "answered": 50,
                               "percent": 100.0},
                              {"answer": 2, "rows": 30, "answered": 30,
                               "percent": 100.0},
                              {"answer": 3, "rows": 20, "answered": 0,
                               "percent": 0.0}]}, counted)
        self.assertEqual("refused", refused["status"])
        self.assertEqual("accepted", accepted["status"])
        runner = self.runners[0]
        self.assertIn("skip_pattern", [tool["name"] for tool in runner.tools])
        self.assertIn("Use `skip_pattern` to see who answered", runner.system)

    def test_a_fill_with_no_route_variable_has_no_skip_tool(self):
        runners: list = []
        section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["subnatid1"],
            find=geo.good_find(), batch_id="s1",
            runner_factory=geo.factory(runners, [[geo.call(
                "subnatid1", geo.subnatid1_recode())]]),
            column_loader=lambda: geo_columns(0))
        self.assertNotIn("skip_pattern", [tool["name"] for tool in runners[0].tools])
        self.assertNotIn("skip_pattern", runners[0].system)


class DataChainCardTests(routes_tests.RouteCase):
    def rows(self):
        rows = routes_tests.mockup_rows()
        rows.pop("age")
        return rows

    def test_the_card_title_the_counts_and_the_flag(self):
        proposal = data_chain_proposal()
        root = self.attempt(proposal, self.rows())
        saved = json.loads((root / "result.json").read_text())
        # Code counted the steps; the counts are those of step_counts.
        self.assertEqual(route_chain.step_counts(proposal, self.rows()),
                         saved["diagnostics"]["chain_steps"])
        text = "\n".join(self.card(root))
        # The card folds long lines; the checks read the words in one line.
        words = " ".join(text.split())
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"LOGIC      chain inferred from the data "
                               r"\(no questionnaire\)\n")
        self.assertIn("steps of the chain", text)
        self.assertIn("E2 is asked if e1 = 1 (from the data; routes 2, 3, 5, 6)", text)
        self.assertIn("E3 is asked if e1 = 1 (from the data; routes 2, 3, 4, 5, 6, 7, 8)",
                      text)
        self.assertIn("e1 = 1: 12 of 14 answered (85.7%); e1 = 2: 0 of 3 answered "
                      "(0.0%); blank: 0 of 1 answered (0.0%)", words)
        self.assertIn("e1 = 1: 10 of 14 answered (71.4%)", words)
        self.assertIn("answered anyway: 0 of the 4 people outside the condition (0.0%)",
                      text)
        self.assertIn("reason: E3 is blank when E1 is not Yes.", text)
        self.assertIn("Check the chain before you approve: 2 steps come from the "
                      "data, not from a printed filter.", words)
        # The data part stays.
        # CHANGED (2026-10-26, screen layout): the data part has the layout
        # of the LOGIC mockup: the GLD value first, then the condition as a
        # bullet. It was the table row with the column "GLD map".
        self.assertRegex(text, r"2   educat7 = 2\n +\* e1 == 1 & e2 == 2 & e3 == 1\n")
        self.assertIn("Ready for your decision", text)

    def test_the_stata_block_does_not_change_with_the_chain_source(self):
        # The chain source and the data steps are evidence for the card. The
        # data logic that runs, and so the Stata block, is the same.
        proposal = data_chain_proposal()
        plain = copy.deepcopy(proposal)
        for route in plain["construction"]["routes"]:
            route.pop("chain_source", None)
            route.pop("data_steps", None)
        data_root = self.attempt(proposal, self.rows(), name="a-data")
        plain_root = self.attempt(plain, self.rows(), name="a-plain")
        self.assertEqual((plain_root / "rendered-block.do").read_text(),
                         (data_root / "rendered-block.do").read_text())
        self.assertIn("replace educat7 = 2 if educat7 == . & e1 == 1 & e2 == 2 & "
                      "e3 == 1", (data_root / "rendered-block.do").read_text())

    def test_tampered_step_counts_cannot_be_saved(self):
        def tamper(display):
            display = copy.deepcopy(display)
            display["chain_steps"][0]["answers"][0]["rows"] += 1
            return display

        with self.assertRaises(review.ProposalReviewError):
            self.attempt(data_chain_proposal(), self.rows(), display=tamper)

        def dropped(display):
            display = copy.deepcopy(display)
            del display["chain_steps"]
            return display

        with self.assertRaises(review.ProposalReviewError):
            self.attempt(data_chain_proposal(), self.rows(), display=dropped)

    def test_a_questionnaire_survey_keeps_the_source_questionnaire(self):
        root = self.attempt(routes_tests.mockup_proposal(), routes_tests.mockup_rows())
        saved = json.loads((root / "result.json").read_text())
        self.assertNotIn("chain_steps", saved["diagnostics"])
        text = "\n".join(self.card(root))
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"LOGIC      questionnaire\n")
        self.assertNotIn("steps of the chain", text)
        self.assertNotIn("Check the chain", text)
        self.assertNotIn("from the data", text)

    def test_a_mixed_chain_marks_each_step(self):
        proposal = data_chain_proposal(printed_e2=True)
        root = self.attempt(proposal, self.rows())
        saved = json.loads((root / "result.json").read_text())
        # Only the data steps (E3) are counted.
        self.assertEqual({"E3"}, {item["question"]
                                  for item in saved["diagnostics"]["chain_steps"]})
        text = "\n".join(self.card(root))
        self.assertIn("chain: printed steps and data steps", text)
        self.assertIn("E3 is asked if e1 = 1 (from the data; routes 2, 3, 4, 5, 6, 7, 8)",
                      text)
        self.assertIn("E2: Asked if E1 = Yes (printed, page 12; routes 2, 3, 5, 6)", text)
        self.assertNotIn("E2 is asked if", text)
        self.assertIn("Check the chain before you approve: 1 step comes from the "
                      "data, not from a printed filter.", " ".join(text.split()))


# ---------------------------------------------------------------------------
# Addition D.7: the decision order
# ---------------------------------------------------------------------------


class DecisionOrderTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.survey = Path(self.folder.name) / "INV_2024_LFS"
        self.searches = 0

    def file(self, folder, name, text="invented"):
        path = self.survey / "Doc" / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def counted_search(self, paths):
        self.searches += 1
        return route_chain.search_pdfs(paths)

    def check(self, **options):
        return route_chain.chain_check(self.survey, search=self.counted_search,
                                       **options)

    def test_a_questionnaire_survey_makes_no_extra_request(self):
        self.file("Questionnaires", "LFS 2024 Questionnaire.pdf")
        self.file("Questionnaires", "codebook.xml", "<codeBook/>")
        with mock.patch.object(route_chain, "_ddi_rules",
                               side_effect=AssertionError("read")), \
                mock.patch.object(route_chain, "_sheet_rules",
                                  side_effect=AssertionError("read")):
            found = self.check()
        self.assertEqual({"source": "questionnaire",
                          "questionnaires": ["LFS 2024 Questionnaire.pdf"],
                          "searches": 0}, found)
        self.assertEqual(0, self.searches)
        # The fill then works as before: no runtime part.
        self.assertIsNone(route_chain.runtime_facts(found))

    def test_a_ddi_codebook_with_universe_lines_gives_printed_steps(self):
        ddi_xml(self.survey / "Doc" / "Questionnaires" / "INV_2024_LFS.xml",
                names=("e1", "e2", "e3"))
        found = self.check(columns=["e2", "e3"])
        self.assertEqual("codebook", found["source"])
        self.assertEqual("ddi", found["kind"])
        self.assertEqual([{"column": "e2", "rule": "Invented persons aged 15 and older"},
                          {"column": "e3", "rule": "Invented persons aged 15 and older"}],
                         found["rules"])
        self.assertEqual(0, self.searches)
        facts = route_chain.runtime_facts(found)
        self.assertEqual(found["rules"], facts["rules"])
        self.assertIn("A step that these lines or pages print is a questionnaire "
                      "step.", facts["rule"])

    def test_an_excel_codebook_with_a_universe_column_gives_printed_steps(self):
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.append(["Variable", "Label", "Universe"])
        sheet.append(["e2", "Completed", "If e1 = 1"])
        sheet.append(["e3", "Level", "If e1 = 1"])
        sheet.append(["e9", "Other", None])
        path = self.survey / "Doc" / "Technical" / "Data dictionary.xlsx"
        path.parent.mkdir(parents=True, exist_ok=True)
        book.save(path)
        found = self.check()
        self.assertEqual({"source": "codebook", "kind": "sheet",
                          "codebook": "Data dictionary.xlsx",
                          "rules": [{"column": "e2", "rule": "If e1 = 1"},
                                    {"column": "e3", "rule": "If e1 = 1"}],
                          "searches": 0}, found)
        self.assertEqual(0, self.searches)

    def test_a_sheet_with_no_rule_column_gives_no_rule(self):
        self.file("Technical", "codebook.csv", "Variable,Label\ne2,Completed\n")
        found = self.check()
        self.assertEqual("data", found["source"])
        self.assertEqual(0, self.searches)

    def test_a_pdf_codebook_makes_at_most_one_search(self):
        make_pdf(self.survey / "Doc" / "Questionnaires" / "LFS codebook.pdf", [
            {"lines": ["e1 Ever attended school"]},
            {"lines": ["e3 Highest level", "Universe: persons with e1 = 1"]},
            {"lines": ["e4 Skip to e6 when e3 is blank"]}])
        make_pdf(self.survey / "Doc" / "Technical" / "Codebook part 2.pdf", [
            {"lines": ["e7 Field of study"]}])
        found = self.check()
        self.assertEqual(1, self.searches)
        self.assertEqual({"source": "codebook", "kind": "pdf",
                          "codebook": "LFS codebook.pdf",
                          "pages": [{"file": "LFS codebook.pdf", "page": 2},
                                    {"file": "LFS codebook.pdf", "page": 3}],
                          "searches": 1}, found)

    def test_no_rule_found_gives_data_steps(self):
        make_pdf(self.survey / "Doc" / "Questionnaires" / "codebook.pdf", [
            {"lines": ["e1 Ever attended school"]}, {"lines": ["e3 Highest level"]}])
        found = self.check()
        self.assertEqual(1, self.searches)
        self.assertEqual("data", found["source"])
        # CHANGED (2026-10-28, stale texts): the rule was "Each route needs
        # chain_source data and data_steps." A route without them gets a
        # flag since the check audit, and the rule says so.
        self.assertEqual("Give each route with a step chain_source data and its "
                         "data_steps. A route without them gets a flag on the card.",
                         route_chain.runtime_facts(found)["rule"])
        # CHANGED (2026-10-27, check audit): the fill check flags a printed
        # chain, and gives no flag for the data chain. It refused the printed
        # chain (item PC-03, owner: "checks flag, never block"). The texts
        # are the flag texts now, and the call has no columns.
        printed = routes_tests.mockup_proposal()
        problems = route_chain.route_problems(printed, kind="several questions",
                                              chain=found)
        self.assertEqual(7, len(problems))
        self.assertEqual(("Route 2: the documents print no skip rule (no "
                          "questionnaire, and the codebook check found none), but "
                          "the chain of the route comes from the questionnaire.",
                          "/construction/routes/1/chain_source"), problems[0])
        self.assertEqual([], route_chain.route_problems(
            data_chain_proposal(), kind="several questions", chain=found))
        # A data route whose step has no data step gets a flag too.
        partial = data_chain_proposal(printed_e2=True)
        problems = route_chain.route_problems(partial, kind="several questions",
                                              chain=found)
        self.assertIn(("Route 2: no document prints the filter of E2, and the "
                       "route has no data step for it.",
                       "/construction/routes/1/data_steps"), problems)

    def test_only_codebooks_need_no_read(self):
        # Added (2026-10-07, cost): the questionnaire read of LS runs only for
        # a document whose name is not a codebook name. The refs are invented.
        books = {"documents": [{"ref": "Doc/Technical/LFS codebook.pdf"},
                               {"ref": "Doc/Questionnaires/Data_Dictionary.pdf"}],
                 "files": [{"ref": "Doc/Technical/INV_2024_LFS.xml"},
                           {"ref": "Doc/Technical/variable list.xlsx"}]}
        # (C) Codebooks only, or no document: no read.
        self.assertFalse(route_chain.needs_read(books))
        self.assertFalse(route_chain.needs_read({"documents": []}))
        self.assertFalse(route_chain.needs_read(None))
        # (W) A questionnaire, a file of Doc/Technical that is no codebook, or
        # a file with no name needs the read.
        for extra in ({"ref": "Doc/Questionnaires/LFS 2024 Questionnaire.pdf"},
                      {"ref": "Doc/Technical/Methodology report.pdf"},
                      {"id": "technical-x"}):
            with self.subTest(extra=extra):
                self.assertTrue(route_chain.needs_read(
                    {**books, "documents": [*books["documents"], extra]}))

    def test_no_document_gives_data_steps(self):
        found = self.check()
        self.assertEqual({"source": "data", "codebook": None, "searches": 0,
                          "reason": "the survey has no questionnaire and no codebook"},
                         found)

    def test_a_pdf_codebook_with_many_hits_gives_the_first_pages(self):
        # Added (2026-10-08, chain check once): the search stops early, and
        # the answer is the one of a full search. The PDF is invented.
        make_pdf(self.survey / "Doc" / "Technical" / "LFS codebook.pdf",
                 [{"lines": [f"q{number} Universe: invented persons"]}
                  for number in range(1, route_chain.MAX_PAGES + 6)])
        full = route_chain.chain_check(
            self.survey, search=lambda paths: route_chain.search_pdfs(
                paths, limit=None))
        found = self.check()
        self.assertEqual(full, found)
        self.assertEqual(route_chain.MAX_PAGES, len(found["pages"]))
        self.assertEqual(1, self.searches)

    def test_the_fill_opening_carries_the_chain_with_no_questionnaire(self):
        case = unittest.TestCase()
        session_tests.SectionSessionCase.setUp(case)
        try:
            build = geo.write_geo_payload(case)
            runners: list = []
            with mock.patch.object(section_session.route_chain, "chain_check",
                                   return_value={"source": "data", "codebook": None,
                                                 "searches": 0, "reason": "none"}):
                section_session.run_section_fill(
                    case.root, build, section="GEO", variables=["urban"],
                    find=geo.good_find(), batch_id="d1",
                    runner_factory=geo.factory(runners, [[geo.call(
                        "urban", geo.urban_recode())]]))
            opening = json.loads(runners[0].texts[0])
            # CHANGED (2026-10-28, stale texts): the rule was "Each route
            # needs chain_source data and data_steps."
            self.assertEqual({"source": "data", "codebook": None, "reason": "none",
                              "rule": "Give each route with a step chain_source "
                                      "data and its data_steps. A route without "
                                      "them gets a flag on the card."},
                             opening["runtime"]["route_chain"])
        finally:
            case.doCleanups()


class SavedChainCheckTests(unittest.TestCase):
    """Added (2026-10-08, chain check once). Owner, 2026-10-08: "yes, i
    mean, we should not signin all the time... and it should do this once
    per survey". chain_check saves its answer in
    Work/harmonization/chain-check.json, keyed by the documents and the
    column list. Every survey, file, page and column is invented."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.survey = Path(self.folder.name) / "INV_2024_LFS"
        self.home = self.survey / "Work" / "harmonization"
        self.home.mkdir(parents=True)
        self.saved = self.home / route_chain.SAVED_NAME
        self.searches = 0

    def counted_search(self, paths):
        self.searches += 1
        return route_chain.search_pdfs(paths)

    def check(self, survey=None, **options):
        return route_chain.chain_check(survey or self.survey,
                                       search=self.counted_search, **options)

    def pdf(self, name="LFS codebook.pdf", hits=2, folder="Technical"):
        """An invented PDF codebook: page 1 has no skip word, and each of the
        next ``hits`` pages has one."""
        return make_pdf(self.survey / "Doc" / folder / name, [
            {"lines": ["e1 Ever attended school"]},
            *({"lines": [f"e{number} Universe: persons with e1 = 1"]}
              for number in range(2, hits + 2))])

    def pages(self, *numbers, name="LFS codebook.pdf"):
        return {"source": "codebook", "kind": "pdf", "codebook": name,
                "pages": [{"file": name, "page": number} for number in numbers],
                "searches": 1}

    def no_read(self):
        """Patches that fail on any read of a codebook or a PDF."""
        stack = contextlib.ExitStack()
        for name in ("_ddi_rules", "_sheet_rules"):
            stack.enter_context(mock.patch.object(
                route_chain, name, side_effect=AssertionError("read")))
        stack.enter_context(mock.patch("pypdf.PdfReader",
                                       side_effect=AssertionError("read")))
        return stack

    def test_the_same_documents_read_no_pdf_and_give_the_same_answer(self):
        self.pdf()
        first = self.check(columns=["e3", "e2"])
        self.assertEqual(self.pages(2, 3), first)
        self.assertEqual(1, self.searches)
        self.assertTrue(self.saved.is_file())
        # The column order and case do not change the key.
        with self.no_read():
            second = self.check(columns=["E2", "e3"])
        self.assertEqual(first, second)
        self.assertEqual(1, self.searches)

    def test_a_changed_added_or_removed_document_runs_the_search_again(self):
        path = self.pdf()
        self.check()
        self.assertEqual(1, self.searches)
        held = path.stat()
        # (1) A changed date, same size.
        os.utime(path, ns=(held.st_atime_ns, held.st_mtime_ns + 5_000_000_000))
        self.assertEqual(self.pages(2, 3), self.check())
        self.assertEqual(2, self.searches)
        # (2) A changed size, same date: the new page is in the answer.
        dated = path.stat()
        self.pdf(hits=3)
        os.utime(path, ns=(dated.st_atime_ns, dated.st_mtime_ns))
        self.assertEqual(self.pages(2, 3, 4), self.check())
        self.assertEqual(3, self.searches)
        # (3) A new document.
        other = self.pdf(name="Codebook part 2.pdf", folder="Questionnaires")
        found = self.check()
        self.assertEqual(4, self.searches)
        self.assertEqual("Codebook part 2.pdf", found["codebook"])
        # (4) A removed document.
        other.unlink()
        self.assertEqual(self.pages(2, 3, 4), self.check())
        self.assertEqual(5, self.searches)
        # (5) The other direction: with no change, no search.
        self.assertEqual(self.pages(2, 3, 4), self.check())
        self.assertEqual(5, self.searches)

    def test_another_column_list_runs_the_check_again(self):
        ddi_xml(self.survey / "Doc" / "Questionnaires" / "INV_2024_LFS.xml",
                names=("e1", "e2", "e3"))
        rule = "Invented persons aged 15 and older"
        read = mock.Mock(wraps=route_chain._ddi_rules)
        with mock.patch.object(route_chain, "_ddi_rules", read):
            first = self.check(columns=["e2"])
            second = self.check(columns=["e3"])
        self.assertEqual(2, read.call_count)
        self.assertEqual([{"column": "e2", "rule": rule}], first["rules"])
        self.assertEqual([{"column": "e3", "rule": rule}], second["rules"])
        # Both answers stay saved, so each list reads nothing again.
        with self.no_read():
            self.assertEqual(first, self.check(columns=["e2"]))
            self.assertEqual(second, self.check(columns=["e3"]))
        saved = json.loads(self.saved.read_text(encoding="utf-8"))
        self.assertEqual([["e2"], ["e3"]],
                         [entry["columns"] for entry in saved["answers"]])
        # The file holds no data value of the codebook.
        self.assertNotIn(DDI_SENTINEL, self.saved.read_text(encoding="utf-8"))

    def test_another_column_list_searches_no_pdf_again(self):
        # The PDF search does not depend on the columns: an [s] card of
        # another variable gets the saved pages.
        self.pdf()
        first = self.check(columns=["e2", "e3"])
        with mock.patch("pypdf.PdfReader", side_effect=AssertionError("read")):
            second = self.check(columns=["e3"])
        self.assertEqual(first, second)
        self.assertEqual(1, self.searches)
        # A new document drops the saved pages too.
        self.pdf(name="Codebook part 2.pdf")
        self.check(columns=["e3"])
        self.assertEqual(2, self.searches)

    def test_a_broken_saved_file_is_ignored(self):
        self.pdf()
        expected = self.check()
        good = self.saved.read_text(encoding="utf-8")
        held = json.loads(good)
        wrong_answer = copy.deepcopy(held)
        wrong_answer["answers"][0]["answer"]["values"] = [1, 2]
        wrong_pages = copy.deepcopy(held)
        wrong_pages["answers"] = []
        wrong_pages["search"]["pages"] = "every page"
        # Each case, and whether the check searches the PDF again. A wrong
        # answer next to good saved pages runs the check on those pages.
        cases = {"not json": ("{not json", True), "a list": ("[]", True),
                 "another version": (json.dumps({**held, "version": 99}), True),
                 "answers not a list": (json.dumps({**held, "answers": 5,
                                                    "search": 5}), True),
                 "a wrong answer": (json.dumps(wrong_answer), False),
                 "wrong pages": (json.dumps(wrong_pages), True)}
        for name, (text, searched) in cases.items():
            with self.subTest(name=name):
                before = self.searches
                self.saved.write_text(text, encoding="utf-8")
                self.assertEqual(expected, self.check())
                self.assertEqual(before + searched, self.searches)
                # The check writes a good file again.
                with self.no_read():
                    self.assertEqual(expected, self.check())

    def test_no_harmonization_folder_saves_nothing(self):
        # The other direction: the check makes no folder and works as before.
        survey = Path(self.folder.name) / "INV_2025_LFS"
        make_pdf(survey / "Doc" / "Technical" / "LFS codebook.pdf",
                 [{"lines": ["e2 Universe: persons with e1 = 1"]}])
        self.assertEqual(self.pages(1), self.check(survey))
        self.assertEqual(self.pages(1), self.check(survey))
        self.assertEqual(2, self.searches)
        self.assertEqual([], list(survey.rglob(route_chain.SAVED_NAME)))
        self.assertFalse((survey / "Work").exists())

    def test_a_write_failure_gives_the_answer(self):
        self.pdf()
        with mock.patch.object(route_chain.os, "replace",
                               side_effect=PermissionError("locked")):
            self.assertEqual(self.pages(2, 3), self.check())
        self.assertFalse(self.saved.exists())
        self.assertEqual([], [path.name for path in self.home.iterdir()])
        with mock.patch.object(route_chain, "_saved_place",
                               side_effect=OSError("gone")):
            self.assertEqual(self.pages(2, 3), self.check())
        self.assertEqual(2, self.searches)

    def test_a_questionnaire_survey_saves_nothing(self):
        path = self.survey / "Doc" / "Questionnaires" / "LFS 2024 Questionnaire.pdf"
        path.parent.mkdir(parents=True)
        path.write_text("invented", encoding="utf-8")
        self.pdf()
        self.assertEqual({"source": "questionnaire",
                          "questionnaires": ["LFS 2024 Questionnaire.pdf"],
                          "searches": 0}, self.check())
        self.assertFalse(self.saved.exists())
        self.assertEqual(0, self.searches)

    def test_the_fill_and_s_get_the_same_chain_facts(self):
        # The fill batch and an [s] card call chain_check_of. Each gets the
        # facts of a check with no saved file, and the PDF is searched once.
        self.pdf()
        fresh = Path(self.folder.name) / "copy" / "INV_2024_LFS"
        shutil.copytree(self.survey / "Doc", fresh / "Doc")
        find = {"shortlist": {"school": {"columns": ["e2"]},
                              "literacy": {"columns": ["e3"]}}}
        from pypdf import PdfReader

        with mock.patch("pypdf.PdfReader", wraps=PdfReader) as reader:
            batch = section_session.chain_check_of(self.survey, find,
                                                   ["school", "literacy"])
            card = section_session.chain_check_of(self.survey, find, ["literacy"])
            again = section_session.chain_check_of(self.survey, find, ["school"])
            opened = reader.call_count
            expected = section_session.chain_check_of(fresh, find, ["literacy"])
        self.assertEqual(1, opened)
        self.assertEqual(self.pages(2, 3), batch)
        for found in (card, again):
            self.assertEqual(route_chain.runtime_facts(expected),
                             route_chain.runtime_facts(found))
        self.assertFalse((fresh / "Work").exists())


class PdfSearchStopTests(unittest.TestCase):
    """Added (2026-10-08, chain check once). Owner, 2026-10-08: "yes, i
    mean, we should not signin all the time... and it should do this once
    per survey". The one search of the PDF codebooks stops when it holds
    MAX_PAGES hit pages. Every PDF, page and line is invented."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        # Two PDFs. In the first, every third page holds a skip word (8
        # hits in 24 pages). In the second, every page holds one (30 hits).
        self.first = make_pdf(root / "A codebook.pdf", [
            {"lines": [f"a{number} Universe: invented persons" if number % 3 == 0
                       else f"a{number} Invented label"]}
            for number in range(1, 25)])
        self.second = make_pdf(root / "B codebook.pdf", [
            {"lines": [f"b{number} Skip to b{number + 2}"]}
            for number in range(1, 31)])
        self.paths = [self.first, self.second]

    def counted(self, **options):
        """The search, and the number of pages whose text it extracted."""
        from pypdf import PageObject

        original = PageObject.extract_text
        reads: list[int] = []

        def extract(page, *args, **kwargs):
            reads.append(1)
            return original(page, *args, **kwargs)

        with mock.patch.object(PageObject, "extract_text", extract):
            found = route_chain.search_pdfs(self.paths, **options)
        return found, len(reads)

    def test_the_early_stop_gives_the_first_pages_of_a_full_search(self):
        full, full_reads = self.counted(limit=None)
        self.assertEqual(8 + 30, len(full))
        self.assertEqual(24 + 30, full_reads)
        found, reads = self.counted()
        self.assertEqual(full[:route_chain.MAX_PAGES], found)
        # The order of the files and pages stays.
        self.assertEqual([{"file": "A codebook.pdf", "page": number}
                          for number in range(3, 25, 3)], found[:8])
        self.assertEqual({"file": "B codebook.pdf", "page": 12}, found[-1])
        # 24 pages of the first PDF, and 12 of the second: no page after the
        # last kept hit is read.
        self.assertEqual(24 + 12, reads)

    def test_fewer_hits_than_the_limit_give_every_hit(self):
        # The other direction: the stop does not drop a hit below the limit.
        full, _reads = self.counted(limit=None)
        found, reads = self.counted(limit=len(full) + 1)
        self.assertEqual(full, found)
        self.assertEqual(24 + 30, reads)
        # A limit of one keeps the first hit only.
        self.assertEqual(full[:1], route_chain.search_pdfs(self.paths, limit=1))


if __name__ == "__main__":
    unittest.main()
