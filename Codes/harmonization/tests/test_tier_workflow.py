"""Section prerequisites and one shared tier session, with no paid calls.

The scripted model uses the real payload builder, dispatch, executor,
checks, cards, approval store and replay on an invented four-person survey.
"""
import json
from pathlib import Path
import sys
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
               HERE.parents[1] / "readiness" / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import harmonize
import export_do
import payload_builder
import plan_page
import run_fixtures as rf
import schema_catalog
import section_run
from test_approved_columns import JobRunCase, job_copy


class TierWorkflowTests(JobRunCase):
    def run_selected(self, script, section, decisions, *, prerequisites=True):
        lines = []
        questions = {}

        def ask(prompt):
            cards = rf.shown_cards(lines)
            variable = cards[-1] if cards else ""
            answer = decisions.get(variable, "k")
            questions[variable] = questions.get(variable, 0) + 1
            if questions[variable] > 3:
                answer = None
            lines.append(prompt + (answer or ""))
            return answer

        code = section_run.run(
            self.survey, section=section, say=lines.append, ask=ask,
            runner_factory=script.factory if script else rf.refuse,
            with_prerequisites=prerequisites)
        return code, lines

    def tier_script(self):
        script = self.script()
        script.find_columns["empstat"] = ["q_work"]
        script.proposals["empstat"] = lambda _opening: job_copy(
            "empstat", "q_work", scope_lstatus=True)
        original = script.find

        def find(opening):
            calls = original(opening)
            found = calls[0][1]
            extracted = rf.extract(opening["questionnaires"][0]["document_id"])
            found.update(extracted)
            for variable in ("minlaborage", "lstatus", "icls_v"):
                if variable in found["shortlist"]:
                    found["shortlist"][variable] = {
                        "columns": ["q_work"], "question_ids": ["Q1"]}
            if "lstatus" in found["shortlist"]:
                found["shortlist"]["lstatus"]["classification"] = {
                    "kind": "several questions",
                    "reason": "The questionnaire supplies the labor-status routing.",
                    "chain": "questionnaire"}
            return calls

        script.find = find
        return script

    def test_job_runs_only_missing_prerequisites_before_job(self):
        script = self.script()
        code, lines = self.run_selected(script, "JOB", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v",
                                    "whours", "firmsize_l", "firmsize_u")})
        self.assertEqual(0, code, "\n".join(lines))
        cards = rf.shown_cards(lines)
        self.assertEqual(["age", "minlaborage", "lstatus", "icls_v"], cards[:4])
        self.assertNotIn("male", cards)
        self.assertNotIn("hhid", cards)
        self.assertEqual(["DEM", "LS", "JOB"], script.sections("section_fill_task"))
        dem = next(item["opening"] for item in script.sessions
                   if item.get("kind") == "section_find_task"
                   and item.get("section") == "DEM")
        self.assertEqual(["age"], [entry["variable"] for entry in dem["section_brief"]])
        replay = section_run.RunState()
        section_run.replay_saved(self.survey, state=replay)
        self.assertEqual([None, 3, 1, 3], replay.approved.column("lstatus"))
        self.assertEqual([None, None, 35, None], replay.approved.column("whours"))

    def test_tier_has_one_shared_find_fill_then_approved_parent_execution(self):
        script = self.tier_script()
        code, lines = self.run_selected(script, "TIER1", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v", "empstat")})
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-21, tier 1 in one run): tier 1 has two fills,
        # one after the other in the same run (schema_catalog.TIER1_FILLS),
        # and still one find. The assertion was one fill session. Owner,
        # 2026-10-20: "i dont want to approv elstatus, i want it in one
        # run.. all of them".
        self.assertEqual(["section_find_task", "section_fill_task",
                          "section_fill_task"], script.kinds())
        self.assertEqual(["TIER1", "TIER1"], script.sections("section_fill_task"))
        cards = rf.shown_cards(lines)
        self.assertLess(cards.index("age"), cards.index("minlaborage"))
        self.assertLess(cards.index("minlaborage"), cards.index("lstatus"))
        self.assertLess(cards.index("lstatus"), cards.index("empstat"))
        # CHANGED (2026-10-21, tier 1 in one run): whours is a tier 1
        # variable now, so it has a card after lstatus. The assertion was
        # assertNotIn("whours", cards). A JOB variable outside tier 1
        # (firmsize_l, which the script also fills) still has no card.
        # Owner, 2026-10-20: "for tier 1 can we add whours empstat ocusec
        # and wage_no_compen?".
        self.assertLess(cards.index("lstatus"), cards.index("whours"))
        self.assertNotIn("firmsize_l", cards)
        self.assertNotIn("firmsize_u", cards)
        state = section_run.RunState()
        section_run.replay_saved(self.survey, state=state)
        self.assertEqual([None, 3, 1, 3], state.approved.column("lstatus"))
        self.assertEqual([None, None, 1, None], state.approved.column("empstat"))
        proposal = json.loads((self.attempt("empstat") / "proposal.json").read_text())
        self.assertEqual("DRAFT", proposal["dependency_revisions"]["lstatus"])
        self.assertEqual("TIER1", state.payload_sections["age"])
        record, _shared = export_do._current_record(
            self.survey, "empstat", payload_builder._assembly_inputs(self.survey))
        self.assertEqual("TIER1", record.section)
        self.assertIn("lstatus", record.block)

    def test_section_approvals_are_reused_by_tier(self):
        rf.approve_age(self)
        age_attempt = self.attempt("age")
        script = self.tier_script()
        code, lines = self.run_selected(script, "TIER1", {
            name: "a" for name in ("minlaborage", "lstatus", "icls_v")})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(age_attempt, self.attempt("age"))
        # CHANGED (2026-10-21, tier 1 in one run): tier 1 has two fills,
        # one after the other in the same run (schema_catalog.TIER1_FILLS),
        # and still one find. The assertion was one fill session. Owner,
        # 2026-10-20: "i dont want to approv elstatus, i want it in one
        # run.. all of them".
        self.assertEqual(["section_find_task", "section_fill_task",
                          "section_fill_task"], script.kinds())
        opening = script.sessions[0]["opening"]
        self.assertNotIn("age", [item["variable"] for item in opening["section_brief"]])
        self.assertIn("lstatus approved", "\n".join(lines))

    def test_model_declared_parent_moves_before_child_without_bypassing_template_guard(self):
        script = self.tier_script()
        proposal = job_copy("weight_q", "q_work")
        proposal["scope"]["applies_if"] = {
            "input": {"gld_variable": "age"}, "operator": "ge", "value": 18}
        proposal["dependencies"] = ["age"]
        proposal["dependency_revisions"] = {}
        script.find_columns["weight_q"] = ["q_work"]
        script.proposals["weight_q"] = lambda _opening: proposal
        code, lines = self.run_selected(script, "TIER1", {"age": "a"})
        self.assertEqual(0, code, "\n".join(lines))
        cards = rf.shown_cards(lines)
        self.assertLess(cards.index("age"), cards.index("weight_q"))
        replay = section_run.RunState()
        section_run.replay_saved(self.survey, state=replay)
        self.assertIn("age", replay.approved)
        self.assertNotIn("weight_q", replay.approved)
        # The official template puts weight_q before age. Its existing
        # rendering guard keeps this accepted draft from being approved.
        self.assertIn("local failure", "\n".join(lines))
        saved = json.loads((self.attempt("weight_q") / "proposal.json").read_text())
        self.assertEqual("DRAFT", saved["dependency_revisions"]["age"])

    def test_tier_approvals_are_reused_by_job(self):
        code, lines = self.run_selected(self.tier_script(), "TIER1", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v")})
        self.assertEqual(0, code, "\n".join(lines))
        parents = {name: self.attempt(name) for name in ("age", "minlaborage", "lstatus")}
        script = self.script()
        code, lines = self.run_selected(script, "JOB", {"whours": "a"})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["JOB"], script.sections("section_fill_task"))
        self.assertEqual(["JOB"], script.sections("section_find_task"))
        self.assertEqual(parents, {name: self.attempt(name) for name in parents})

    def test_tier_resumes_saved_proposals_without_model_calls(self):
        code, lines = self.run_selected(self.tier_script(), "TIER1", {"age": None})
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        code, lines = self.run_selected(None, "TIER1", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v")})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn("lstatus approved", "\n".join(lines))

    def test_skipped_age_leaves_lstatus_waiting(self):
        code, lines = self.run_selected(self.tier_script(), "TIER1", {
            "age": "k", "minlaborage": "a"})
        self.assertEqual(0, code, "\n".join(lines))
        state = section_run.RunState()
        section_run.replay_saved(self.survey, state=state)
        self.assertNotIn("age", state.approved)
        self.assertNotIn("lstatus", state.approved)
        self.assertIn("minlaborage", state.approved)


class TierCliTests(rf.unittest.TestCase):
    def test_tier_routes_through_existing_section_entry(self):
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--tier", "1"])
        self.assertEqual(0, stopped.exception.code)
        self.assertEqual("TIER1", entry.call_args.kwargs["section"])
        after = entry.call_args.kwargs["after_confirmation"]
        self.assertIs(harmonize.continue_with_section, after.func)
        self.assertEqual({"section": "TIER1"}, after.keywords)
        self.assertFalse(entry.call_args.kwargs["whole_run"])

    def test_tier_and_section_are_mutually_exclusive(self):
        with mock.patch.object(harmonize, "run") as entry, mock.patch("sys.stderr"):
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--tier", "1", "--section", "JOB"])
        self.assertEqual(2, stopped.exception.code)
        entry.assert_not_called()
