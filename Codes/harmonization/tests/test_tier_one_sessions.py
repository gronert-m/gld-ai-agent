"""One shared Tier 1 find and fill, using real payloads and scripted replies."""
from __future__ import annotations

import copy
import itertools
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import geo_fixtures as geo
import card_conversation
import payload_builder
import proposal_transport
import proposal_review
import questionnaire_extract as qx
import run_common
import run_fixtures
import schema_catalog
import section_session
import section_run
import session_limits
import test_payload_builder as payload_fixtures
import test_section_session as session_fixtures
from test_approved_columns import job_copy
from test_schema_catalog import unresolved
import test_tier_workflow as workflow_fixtures


class TierOneSessionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = payload_fixtures.PayloadBuilderTests(methodName="runTest")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.plant()
        self.survey = self.fixture.survey
        self.work = self.fixture.work / "harmonization"
        for document in (self.fixture.master / "Doc" / "Questionnaires").glob("*.pdf"):
            document.unlink()

    def build(self, names, *, labor_document=False):
        if labor_document:
            session_fixtures._text_pdf(
                self.fixture.master / "Doc" / "Questionnaires" / "Labor Form.pdf",
                ["Labor questions are for persons aged 14 years and older."])
        return payload_builder.build_and_persist_payload(
            self.survey, section="TIER1", assigned_variables=names)

    @staticmethod
    def find(names):
        return {"questions": [], "shortlist": {
            name: ({"columns": [name], "question_ids": []}
                   if name in {"hhid", "pid", "age", "weight"} else
                   {"columns": ["q_work"], "question_ids": []}
                   if name in {"lstatus", "empstat"} else
                   {"no_source": True, "reason": "No source in this fixture."})
            for name in names}}

    def fill(self, build, names, requests, *, find=None, batch="first", **options):
        runners = []
        result = section_session.run_section_fill(
            self.survey, build, section="TIER1", variables=names,
            find=find or self.find(names), batch_id=batch,
            column_loader=run_common._column_loader(build),
            runner_factory=geo.factory(runners, requests), **options)
        return result, runners

    def test_the_whole_tier_shares_one_find_and_one_fill(self):
        names = schema_catalog.TIER1_VARIABLES
        build = self.build(names)
        find_runners = []
        found = qx.find_or_load(
            self.survey, build, section="TIER1",
            runner_factory=geo.factory(find_runners,
                                       [[(qx.FIND_TOOL, self.find(names))]]))
        proposals = {name: unresolved(name) for name in names}
        proposals["age"] = run_fixtures.age_retained()
        proposals["empstat"] = job_copy("empstat", "q_work", scope_lstatus=True)
        # A child may be submitted before its same-batch parent has a draft.
        order = ["empstat", *[name for name in names if name != "empstat"]]
        result, fill_runners = self.fill(
            build, names, [[geo.call(order[0], proposals[order[0]])],
                           [geo.call(name, proposals[name]) for name in order[1:]]],
            find=found)

        self.assertEqual({}, result.failed)
        self.assertEqual(set(names), set(result.accepted))
        self.assertEqual(1, len(find_runners))
        self.assertEqual(1, len(fill_runners))
        self.assertEqual(1, find_runners[0].requests)
        self.assertEqual(2, fill_runners[0].requests)
        self.assertEqual(50, find_runners[0].max_requests)
        self.assertEqual(50, fill_runners[0].max_requests)
        opening = json.loads(fill_runners[0].texts[0])
        self.assertEqual(set(names), set(opening["runtime"]["deferred_dependencies"]))
        self.assertEqual({}, opening["shared_payload"]["approved_dependencies"])
        self.assertIn("The labor-status agent (LS) fills", fill_runners[0].system)
        self.assertIn("column_index", opening["evidence"])
        child = json.loads((result.attempts["empstat"] / "proposal.json").read_text())
        self.assertEqual({"lstatus": proposal_transport.DRAFT_DEPENDENCY_REVISION},
                         child["dependency_revisions"])
        # Acceptance saves drafts only. Execution and approval happen at review.
        self.assertFalse(list(self.work.rglob("approval.json")))
        self.assertFalse(list(self.work.rglob("result.json")))

    def find_searches(self, count):
        # New searches exercise the request ceiling without triggering the
        # separate stop for repeated work.
        return [[("search_questionnaire", {"query": f"age question {i}"})]
                for i in range(count)]

    def test_find_can_submit_on_request_50(self):
        names = ("age",)
        build = self.build(names, labor_document=True)
        runners = []
        found = qx.find_or_load(
            self.survey, build, section="TIER1",
            runner_factory=geo.factory(runners, self.find_searches(49) + [
                [(qx.FIND_TOOL, self.find(names))]]))
        self.assertEqual(self.find(names), found)
        self.assertEqual(50, runners[0].requests)

    def test_find_does_not_send_request_51(self):
        names = ("age",)
        build = self.build(names, labor_document=True)
        runners = []
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "no valid result"):
            qx.find_or_load(
                self.survey, build, section="TIER1",
                runner_factory=geo.factory(runners, self.find_searches(50) + [
                    [(qx.FIND_TOOL, self.find(names))]]))
        self.assertEqual(50, runners[0].requests)

    def profile_reads(self, count):
        columns = ("age", "weight", "q_work", "digit_code", "hhid", "pid")
        groups = (list(group) for size in range(1, len(columns) + 1)
                  for group in itertools.combinations(columns, size))
        return [[("read_column_profiles", {"columns": group})]
                for group in itertools.islice(groups, count)]

    def test_fill_can_submit_on_request_50(self):
        build = self.build(("age",))
        result, runners = self.fill(build, ["age"], self.profile_reads(49) + [
            [geo.call("age", run_fixtures.age_retained())]])
        self.assertEqual({}, result.failed)
        self.assertEqual({"age"}, set(result.accepted))
        self.assertEqual(50, runners[0].requests)

    def test_fill_stops_at_50_and_reports_its_limit(self):
        build = self.build(("age",))
        result, runners = self.fill(build, ["age"], self.profile_reads(50) + [
            [geo.call("age", run_fixtures.age_retained())]])
        self.assertEqual(50, runners[0].requests)
        self.assertEqual(50, json.loads(runners[0].texts[0])["runtime"]["request_limit"])
        self.assertEqual("request_limit", result.stop)
        self.assertFalse(result.accepted)
        self.assertIn("50-request limit", result.stopped["age"])

    def test_repeated_work_still_stops_before_the_higher_limit(self):
        build = self.build(("age",))
        result, runners = self.fill(build, ["age"], self.profile_reads(1) * 50)
        self.assertEqual("no_progress", result.stop)
        self.assertEqual(1 + section_session.MAX_CONSECUTIVE_NO_PROGRESS,
                         runners[0].requests)

    def test_saved_find_is_reused_when_only_remaining_variables_are_filled(self):
        names = ("age", "minlaborage", "lstatus", "empstat")
        build = self.build(names)
        runners = []
        found = qx.find_or_load(
            self.survey, build, section="TIER1",
            runner_factory=geo.factory(runners, [[(qx.FIND_TOOL, self.find(names))]]))
        first, _ = self.fill(build, ["age"], [[geo.call("age", run_fixtures.age_retained())]],
                             find=found)
        age_current = self.work / "variables" / "age" / "current.json"
        previous = age_current.read_bytes()
        with mock.patch.object(qx, "SectionFindSession",
                               side_effect=AssertionError("A saved find must not rerun")):
            reused = qx.find_or_load(self.survey, build, section="TIER1",
                                     variables=["lstatus", "empstat"])
        remaining, fill_runners = self.fill(
            build, ["lstatus", "empstat"],
            [[geo.call(name, unresolved(name)) for name in ("lstatus", "empstat")]],
            find=reused, batch="remaining")
        self.assertEqual(found, reused)
        self.assertEqual({"age"}, set(first.accepted))
        self.assertEqual({"lstatus", "empstat"}, set(remaining.accepted))
        self.assertEqual(previous, age_current.read_bytes())
        self.assertEqual(1, len(runners))
        self.assertEqual(1, len(fill_runners))

    def test_shared_find_carries_a_cited_labor_filter_into_fill(self):
        names = ("age", "minlaborage", "lstatus")
        build = self.build(names, labor_document=True)
        shared, tasks = payload_builder.load_verified_payload_records(build, names)
        document = shared["questionnaires"]["documents"][0]
        found = self.find(names)
        found["labor_universe"] = {
            "document_id": document["id"], "page": 1,
            "text_original": "Labor questions are for persons aged 14 years and older.",
            "text_en": "Labor questions are for persons aged 14 years and older."}
        runners = []
        accepted = qx.find_or_load(
            self.survey, build, section="TIER1",
            runner_factory=geo.factory(runners, [[(qx.FIND_TOOL, found)]]))
        result, fill_runners = self.fill(
            build, names, [[geo.call(name, unresolved(name)) for name in names]],
            find=accepted)
        self.assertEqual({}, result.failed)
        opening = json.loads(fill_runners[0].texts[0])
        self.assertEqual(found["labor_universe"], opening["evidence"]["labor_universe"])
        self.assertIn("labor_universe", runners[0].system)
        invalid = copy.deepcopy(found)
        invalid["labor_universe"]["page"] = 2
        schema = qx.find_schema({name: tasks[name]["output"]["schema"]
                                 for name in names}, names)
        errors = qx.validate_find(invalid, schema,
                                  section_session.questionnaire_page_counts(shared),
                                  [column["variable"] for column in shared["columns"]], names)
        self.assertTrue(any("/labor_universe/page" in error for error in errors), errors)

    def test_a_later_dependency_cycle_is_repaired_before_persistence(self):
        names = ("age", "weight")
        build = self.build(names)
        age = run_fixtures.age_retained()
        age["scope"]["applies_if"] = {
            "input": {"gld_variable": "weight"}, "operator": "gt", "value": 0}
        age["dependencies"] = ["weight"]
        weight = job_copy("weight", "weight")
        weight["scope"]["applies_if"] = {
            "input": {"gld_variable": "age"}, "operator": "ge", "value": 14}
        weight["dependencies"] = ["age"]
        result, runners = self.fill(
            build, names, [[geo.call("age", age), geo.call("weight", weight)]])
        self.assertIn("age", result.accepted)
        self.assertNotIn("weight", result.accepted)
        self.assertFalse((result.attempts["weight"] / "proposal.json").exists())
        self.assertIn("cycle", json.dumps(runners[0].replies).lower())
        self.assertIn("repair", json.dumps(runners[0].replies).lower())

    def test_a_resumed_fill_checks_cycles_against_verified_saved_drafts(self):
        names = ("age", "weight")
        build = self.build(names)
        age = run_fixtures.age_retained()
        age["scope"]["applies_if"] = {
            "input": {"gld_variable": "weight"}, "operator": "gt", "value": 0}
        age["dependencies"] = ["weight"]
        first, _ = self.fill(build, ["age"], [[geo.call("age", age)]],
                             find=self.find(names))
        saved = {"age": json.loads(
            (first.attempts["age"] / "proposal.json").read_text())}
        weight = job_copy("weight", "weight")
        weight["scope"]["applies_if"] = {
            "input": {"gld_variable": "age"}, "operator": "ge", "value": 14}
        weight["dependencies"] = ["age"]
        result, runners = self.fill(
            build, ["weight"], [[geo.call("weight", weight)]],
            find=self.find(names), batch="resume", batch_proposals=saved)
        self.assertEqual({}, result.accepted)
        self.assertIn("cycle", json.dumps(runners[0].replies).lower())
        self.assertFalse((result.attempts["weight"] / "proposal.json").exists())
        self.assertEqual({"age"}, set(saved))

    def test_a_card_conversation_cannot_create_a_cycle_with_another_draft(self):
        names = ("age", "weight")
        build = self.build(names)
        weight = job_copy("weight", "weight")
        weight["scope"]["applies_if"] = {
            "input": {"gld_variable": "age"}, "operator": "ge", "value": 14}
        weight["dependencies"] = ["age"]
        first, _ = self.fill(build, names, [[geo.call("age", run_fixtures.age_retained()),
                                            geo.call("weight", weight)]])
        saved = {name: json.loads((first.attempts[name] / "proposal.json").read_text())
                 for name in names}
        revision = run_fixtures.age_retained()
        revision["scope"]["applies_if"] = {
            "input": {"gld_variable": "weight"}, "operator": "gt", "value": 0}
        revision["dependencies"] = ["weight"]
        runners, held = [], {}
        session = card_conversation._start(
            self.survey, build, variable="age", card_root=first.attempts["age"],
            section="TIER1", find=self.find(names), message="Use the weight condition.",
            column_loader=run_common._column_loader(build),
            runner_factory=geo.factory(runners, [[geo.call("age", revision)]]),
            status=None, labor_universe=None, held=held, batch_proposals=saved)
        session.ask("Use the weight condition.", keys=None)
        self.assertFalse(session.accepted)
        self.assertIn("cycle", json.dumps(runners[0].replies).lower())
        self.assertFalse((held["attempt_root"] / "proposal.json").exists())


class TierOnePromptTests(unittest.TestCase):
    def test_section_passages_follow_variables_in_a_combined_batch(self):
        text = "common\n<!-- section: LS -->\nlabor\n<!-- end section -->\n"
        self.assertIn("labor", section_session.prompt_for_section(
            text, "TIER1", ["age", "lstatus"]))
        self.assertNotIn("labor", section_session.prompt_for_section(text, "TIER1", ["age"]))
        self.assertIn("labor", section_session.prompt_for_section(text, "LS"))

    def test_combined_document_map_reads_the_canonical_sections(self):
        # CHANGED (reading by blocks): a bundled slice keeps its shared read-past pages.
        def sliced(_survey, _documents, section, *, extra_agent=None):
            self.assertEqual("TIER1", extra_agent)
            return {"section": section, "documents": [{"document_id": "form"}],
                    "not_mapped": ["manual"]}

        with mock.patch("docmap_use.slice_for", side_effect=sliced) as read:
            mapped = qx.map_slice(Path("/invented"), object(), "TIER1",
                                  ["age", "lstatus", "minlaborage", "empstat"])
        self.assertEqual(["DEM", "LS", "JOB"], [call.args[2] for call in read.call_args_list])
        self.assertEqual(["DEM", "LS", "JOB"], [item["section"] for item in mapped["documents"]])
        self.assertEqual(["manual"], mapped["not_mapped"])


class TierOneCardOrderingTests(unittest.TestCase):
    def test_a_card_edit_reviews_its_new_parent_before_retrying_the_child(self):
        case = workflow_fixtures.TierWorkflowTests(
            methodName="test_tier_has_one_shared_find_fill_then_approved_parent_execution")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = case.tier_script()
        script.find_columns["weight_q"] = ["q_work"]
        script.proposals["weight_q"] = lambda _: job_copy("weight_q", "q_work")
        revision = job_copy("weight_q", "q_work")
        revision["scope"]["applies_if"] = {
            "input": {"gld_variable": "age"}, "operator": "ge", "value": 18}
        revision["dependencies"] = ["age"]
        script.talk_with = run_fixtures.change_then(
            lambda _opening, _first: [geo.call("weight_q", revision)])
        lines, weight_questions, talk_questions = [], [], []

        def ask(prompt):
            if prompt == card_conversation.TALK_QUESTION:
                talk_questions.append(prompt)
                return "Apply the approved age condition." if len(talk_questions) == 1 else ""
            cards = run_fixtures.shown_cards(lines)
            variable = cards[-1] if cards else ""
            if variable == "weight_q":
                weight_questions.append(prompt)
                answer = "s" if len(weight_questions) == 1 else "k"
            else:
                answer = "a" if variable == "age" else "k"
            lines.append(prompt + answer)
            return answer

        code = section_run.run(case.survey, section="TIER1", say=lines.append,
                               ask=ask, runner_factory=script.factory,
                               with_prerequisites=True)
        self.assertEqual(0, code, "\n".join(lines))
        cards = [name for name in run_fixtures.shown_cards(lines)
                 if name in {"weight_q", "age"}]
        self.assertEqual(["weight_q", "age", "weight_q"], cards)
        self.assertEqual(1, script.kinds().count("section_find_task"))
        self.assertEqual(1, script.kinds().count("section_fill_task"))
        proposal = json.loads((case.attempt("weight_q") / "proposal.json").read_text())
        self.assertEqual("DRAFT", proposal["dependency_revisions"]["age"])
        # The fixed Stata template cannot place age before weight_q. The
        # accepted draft is retained, but cannot become an approved result.
        self.assertTrue((case.attempt("weight_q") / proposal_review.LOCAL_FAILURE_RECORD).is_file())
        self.assertFalse((case.attempt("weight_q") / "approval.json").exists())


if __name__ == "__main__":
    unittest.main()
