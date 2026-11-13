"""Agent recommendations enter real Find/Fill, execution and one card decision.

All surveys and model answers are invented. No gateway request is made.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from types import SimpleNamespace
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import compare_fixtures as fx
import compare_plan
import compare_assessment
import reuse_cards
import section_run
from test_reuse_cards import ReuseCase, SUBNATID1, URBAN, chain_entry
from test_section_run import Script


class AssessmentFlowTests(ReuseCase):
    def assessed(self, original, route="fill", *, execution=None):
        entry = copy.deepcopy(original)
        draft = entry["card"]["draft"]
        source = draft["new_source"]
        dataset = self.raw.relative_to(self.root).as_posix()
        entry["assessment"] = {
            "variable": entry["variable"], "route": route,
            "reason": "The questionnaire meaning is equivalent; use the current source.",
            "source_alignments": [{
                "reference": {"dataset": "previous.dta", "variable": draft["source"]},
                "target": [{"dataset": dataset, "variable": source}],
                "role": "value", "relationship": "equivalent", "evidence": []}],
            "adjustments": [], "evidence": [], "gaps": [],
        }
        entry["execution_route"] = execution or ("fill" if route.startswith("reuse") else route)
        entry["reference_logic"] = {"text": "gen urban = Urban_Rural == 1", "file": "previous.do"}
        if entry["execution_route"] != "code":
            entry["card"]["source"] = "agent"
        return entry

    def write_assessed(self, *entries):
        path = self.write_plan(*entries)
        record = json.loads(path.read_text())
        record["assessment"] = {"schema": "gld-reuse-assessment/1"}
        record["assessment_inputs"] = {"files": [], "input_revision": "test",
            "schema_sha256": hashlib.sha256(compare_assessment.SCHEMA_PATH.read_bytes()).hexdigest()}
        record["target_source_inventory"] = {
            self.raw.relative_to(self.root).as_posix(): ["Region", "Urban_Rural"]}
        path.write_text(json.dumps(record))
        return path

    def test_known_sources_run_fill_only_and_keep_reference_evidence_and_card(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        script = Script()
        code, lines, remaining = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], remaining)
        self.assertEqual(["section_fill_task"], [item["kind"] for item in script.sessions])
        evidence = script.sessions[0]["opening"]["evidence"]
        self.assertEqual({"subnatid1", "urban"}, set(evidence["shortlist"]))
        self.assertIn("reference_logic", evidence["shortlist"]["urban"]["reuse_context"])
        self.assertIn("Known sources; revise the construction", text)
        self.assertIn("Find is not repeated", text)
        self.assertTrue((self.current("urban") / reuse_cards.ASSESSMENT_NAME).is_file())
        self.assertEqual(1, text.count("urban approved"))
        # A rerun keeps the approved cards and makes no paid request.
        code, second, remaining = self.run_geo(None)
        self.assertEqual(0, code, "\n".join(second))

    def test_the_reuse_block_shows_the_flags_of_the_decision(self):
        flagged = self.assessed(URBAN)
        flagged["assessment"]["flags"] = ["Cites page 4 of target-q1, which the session did not read."]
        self.write_assessed(self.assessed(SUBNATID1), flagged)
        script = Script()
        code, lines, _ = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("Cites page 4 of target-q1, which the session did not", text)
        self.assertEqual(1, text.count("which the session did not"))
        record = json.loads((self.current("urban") / reuse_cards.ASSESSMENT_NAME).read_text())
        self.assertEqual(flagged["assessment"]["flags"], record["assessment"]["flags"])
        self.assertNotIn("flags", json.loads((self.current("subnatid1")
                                               / reuse_cards.ASSESSMENT_NAME).read_text())["assessment"])

    def test_only_unknown_sources_go_to_find_then_fill_receives_both(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN, "find_fill"))
        script = Script()
        code, lines, _ = self.run_geo(script, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item["kind"] for item in script.sessions])
        brief = script.sessions[0]["opening"]["section_brief"]
        self.assertEqual(["urban"], [item["variable"] for item in brief])
        fill = script.sessions[1]["opening"]
        self.assertEqual({"subnatid1", "urban"}, set(fill["evidence"]["shortlist"]))
        self.assertIn("reuse_context", fill["evidence"]["shortlist"]["subnatid1"])

    def test_partial_assessment_does_not_hide_a_requested_retry_of_failed_find(self):
        first = Script()
        first.find_calls = lambda opening: [("submit_section_find", {"questions": [], "shortlist": {}})]
        code, lines, _ = self.run_geo(first)
        self.assertEqual(2, code, "\n".join(lines))
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN, "find_fill"))
        second = Script()
        ask, lines, _ = self.answers("a", "a")
        start = SimpleNamespace(rebuild=None, scan=None, retry={"GEO"}, carry=(), old_rules=())
        code = section_run.run(self.survey, section="GEO", say=lines.append, ask=ask,
                               runner_factory=second.factory, start=start)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item["kind"] for item in second.sessions])
        self.assertEqual(["urban"], [entry["variable"] for entry in
                                     second.sessions[0]["opening"]["section_brief"]])

    # Added (2026-10-22, reuse review fix): a failed Find with assessed
    # variables marks only the other variables, and a declined retry starts
    # no Find. Owner, 2026-10-22: "please avoid too much strictness in the
    # guardrails".
    FAILED_FIND = staticmethod(lambda opening: [("submit_section_find",
                                                 {"questions": [], "shortlist": {}})])

    FIND_FLAG = "The GEO find gave no valid result. Its variables get unresolved cards."

    def origins(self, variable):
        folder = self.work / "variables" / variable / "attempts"
        return [json.loads((attempt / "task.json").read_text()).get("origin")
                for attempt in sorted(folder.iterdir())]

    def retry_agents(self):
        import resume_scan
        return [item.code for item in resume_scan.failed_finds(
            self.survey, resume_scan.scan(self.survey))]

    def test_a_failed_find_keeps_find_failed_on_the_unassessed_variable(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN, "find_fill"))
        script = Script()
        script.find_calls = self.FAILED_FIND
        # The urban card gets no answer, so it keeps no decision.
        code, lines, _ = self.run_geo(script, "a")
        text = "\n".join(lines)
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item["kind"] for item in script.sessions], text)
        self.assertEqual(["find_failed"], self.origins("urban"))
        self.assertNotIn("the find found no column", text)
        self.assertEqual(1, text.count(self.FIND_FLAG))
        self.assertEqual(["subnatid1"], [task["variable"] for task in
                                         script.sessions[1]["opening"]["tasks"]["variables"]])
        self.assertEqual(["GEO"], self.retry_agents())

    def test_a_failed_find_with_no_plan_gives_the_cards_of_before(self):
        script = Script()
        script.find_calls = self.FAILED_FIND
        code, lines, _ = self.run_geo(script)
        self.assertEqual(["section_find_task"], [item["kind"] for item in script.sessions])
        self.assertEqual(["find_failed"], self.origins("urban"))
        self.assertEqual(["find_failed"], self.origins("subnatid1"))
        self.assertEqual(["GEO"], self.retry_agents())

    def second_run(self, retry):
        first = Script()
        first.find_calls = self.FAILED_FIND
        self.assertEqual(2, self.run_geo(first)[0])
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN, "find_fill"))
        second = Script()
        second.find_calls = self.FAILED_FIND
        ask, lines, _ = self.answers("a", "k", "k")
        start = SimpleNamespace(rebuild=None, scan=None, retry=retry, carry=(), old_rules=())
        code = section_run.run(self.survey, section="GEO", say=lines.append, ask=ask,
                               runner_factory=second.factory, start=start)
        return code, "\n".join(lines), second

    def test_a_declined_retry_with_an_assessed_variable_runs_only_the_fill(self):
        code, text, second = self.second_run(set())
        self.assertEqual(["section_fill_task"], [item["kind"] for item in second.sessions], text)
        self.assertEqual(["subnatid1"], [task["variable"] for task in
                                         second.sessions[0]["opening"]["tasks"]["variables"]])
        self.assertNotIn(self.FIND_FLAG, text)
        self.assertEqual(["find_failed"], self.origins("urban"))

    def test_an_accepted_retry_with_an_assessed_variable_runs_the_find_again(self):
        code, text, second = self.second_run({"GEO"})
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item["kind"] for item in second.sessions], text)
        self.assertEqual(["urban"], [entry["variable"] for entry in
                                     second.sessions[0]["opening"]["section_brief"]])
        self.assertEqual(["find_failed", "find_failed"], self.origins("urban"))

    # Added (2026-10-22, reuse review fix): a run with no reuse plan is the
    # run of before. A saved find refills every find_failed card, and the
    # export question comes before the Find, also when no Find runs.
    def test_with_no_plan_a_saved_find_refills_every_find_failed_card(self):
        import questionnaire_extract
        first = Script()
        first.find_calls = self.FAILED_FIND
        self.assertEqual(2, self.run_geo(first)[0])
        questionnaire_extract.find_or_load(
            self.survey, self.payload(), section="GEO", variables=["subnatid1"],
            runner_factory=Script().factory, say=lambda text: None)
        second = Script()
        code, lines, _ = self.run_geo(second, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        fills = [sorted(task["variable"] for task in item["opening"]["tasks"]["variables"])
                 for item in second.sessions if item["kind"] == "section_fill_task"]
        self.assertEqual([["subnatid1", "urban"]], fills)
        self.assertEqual([None, None], [self.task(name).get("origin")
                                        for name in ("subnatid1", "urban")])

    def test_with_no_plan_and_no_saved_find_a_rerun_makes_no_request(self):
        first = Script()
        first.find_calls = self.FAILED_FIND
        self.assertEqual(2, self.run_geo(first)[0])
        code, lines, _ = self.run_geo(None, "k", "k")
        self.assertEqual(["find_failed"], self.origins("urban"))
        self.assertEqual(["find_failed"], self.origins("subnatid1"))

    def test_the_export_question_comes_when_every_source_is_assessed(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        with mock.patch.object(section_run.document_access, "confirm_exports") as asked:
            code, lines, _ = self.run_geo(Script(), "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, asked.call_count)

    def test_the_export_question_comes_once_in_a_run_with_no_plan(self):
        with mock.patch.object(section_run.document_access, "confirm_exports") as asked:
            code, lines, _ = self.run_geo(Script(), "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, asked.call_count)

    # Added (2026-10-22, reuse review fix): the record says what the run did,
    # and the run writes it only when it used the assessment.
    def with_target(self, original, target):
        entry = self.assessed(original)
        entry["assessment"]["source_alignments"][0]["target"][0]["variable"] = target
        return entry

    def record(self, variable):
        path = self.current(variable) / reuse_cards.ASSESSMENT_NAME
        return json.loads(path.read_text()) if path.is_file() else None

    def test_a_refused_assessed_source_gives_the_card_no_record(self):
        path = self.write_assessed(self.assessed(SUBNATID1), self.with_target(URBAN, "URB_NEW"))
        data = json.loads(path.read_text())
        data["target_source_inventory"][self.raw.relative_to(self.root).as_posix()].append("URB_NEW")
        path.write_text(json.dumps(data))
        script = Script()
        code, lines, _ = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item["kind"] for item in script.sessions])
        self.assertIn("urban: Find will check its source", text)
        self.assertIsNone(self.record("urban"))
        self.assertNotIn("URB_NEW", text.split("Geography (GEO) 2/2 - urban")[1])
        # CHANGED (2026-10-26, screen layout): each point of REUSE is a
        # bullet, and its tag word stands in a column of 16 with no colon.
        self.assertEqual(1, text.count("REUSE      * recommendation"))
        self.assertEqual(reuse_cards.RUN_LINES["fill"], self.record("subnatid1")["run"])
        self.assertEqual(1, text.count("* run             Fill got the assessed sources, "
                                       "and Find did not run."))

    def test_a_reused_code_card_says_that_code_built_it(self):
        self.write_assessed(self.assessed(SUBNATID1, "reuse", execution="code"),
                            self.assessed(URBAN, "unavailable"))
        code, lines, _ = self.run_geo(None, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-26, screen layout): each point of REUSE is a
        # bullet, and its tag word stands in a column of 16 with no colon.
        self.assertIn("* run             Code built this card from the previous "
                      "construction.", text)
        self.assertIn("* run             No Find and no Fill ran for this variable.", text)

    def test_a_find_fill_card_says_that_find_chose_the_sources(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN, "find_fill"))
        code, lines, _ = self.run_geo(Script(), "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(reuse_cards.RUN_LINES["find"], self.record("urban")["run"])
        # CHANGED (2026-10-26, screen layout): each point of REUSE is a
        # bullet, and its tag word stands in a column of 16 with no colon.
        self.assertIn("* run             Find chose the sources, as the assessment "
                      "recommends.", text)

    def test_a_find_fill_card_with_no_source_says_that_find_found_none(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN, "find_fill"))
        script = Script()
        script.no_source.add("urban")
        code, lines, _ = self.run_geo(script, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual("no_source", self.task("urban")["origin"])
        self.assertEqual(reuse_cards.RUN_LINES["find_none"], self.record("urban")["run"])
        self.assertIn("LOGIC      no source: the find found no column for this variable", text)

    def test_a_proposal_with_other_source_columns_gives_one_flag(self):
        self.write_assessed(self.assessed(SUBNATID1), self.with_target(URBAN, "Region"))
        code, lines, _ = self.run_geo(Script(), "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["Region"], self.record("urban")["assessed_columns"])
        self.assertEqual(1, text.count("The proposal reads Urban_Rural, but the assessment named"))
        self.assertIn("urban approved", text)

    def test_a_proposal_with_the_assessed_columns_gives_no_flag(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        code, lines, _ = self.run_geo(Script(), "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["Urban_Rural"], self.record("urban")["assessed_columns"])
        self.assertNotIn("The proposal reads", text)

    # Added (2026-10-22, reuse review fix): the findings that name a variable
    # reach its card and its Fill.
    def test_the_findings_that_name_a_variable_reach_fill_and_the_card(self):
        entry = self.assessed(URBAN)
        entry["assessment"]["new_sources"] = [{
            "source": {"dataset": "persons.dta", "variable": "SettlementType"},
            "disposition": "better_source", "reason": "It records the settlement directly."}]
        entry["assessment"]["shared_setup"] = [{"kind": "assembly",
                                                "description": "The person file now holds the area."}]
        self.write_assessed(self.assessed(SUBNATID1), entry)
        script = Script()
        code, lines, _ = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        context = script.sessions[0]["opening"]["evidence"]["shortlist"]["urban"]["reuse_context"]
        self.assertEqual("SettlementType",
                         context["recommendation"]["new_sources"][0]["source"]["variable"])
        self.assertEqual("assembly", context["recommendation"]["shared_setup"][0]["kind"])
        # CHANGED (2026-10-26, screen layout): each point of REUSE is a
        # bullet, and its tag word stands in a column of 16 with no colon.
        self.assertIn("* new source      SettlementType (better source): It records "
                      "the", text)
        self.assertIn("shared setup (assembly): The person file now holds the area.", text)
        self.assertNotIn("new_sources", script.sessions[0]["opening"]["evidence"]["shortlist"]
                         ["subnatid1"]["reuse_context"]["recommendation"])

    # Added (2026-10-22, reuse review fix): the compared file names map to
    # the files that prep reads before the lineage lookup. The prep plans and
    # the .sav names are invented.
    def resolve(self, assembly, inventory, targets, available):
        import run_common
        prep = run_common._harmonization_root(self.survey).parent / "harmonization-prep"
        prep.mkdir(parents=True, exist_ok=True)
        (prep / "assembly-plan.json").write_text(json.dumps(assembly))
        plan = reuse_cards.Plan(path=prep, reference="TST 2023 V02", source_inventory=inventory)
        payload = SimpleNamespace(available_columns=available)
        return reuse_cards._assembled_sources(self.survey, payload, plan, targets)

    MERGE = {"master": "persons.dta", "steps": [{
        "n": 1, "operation": "merge", "input": "household.dta", "key": ["hhid"],
        "left_key": ["hhid"], "right_key": ["hhid"], "expected": "m:1",
        "using_columns_dropped": ["Urban_Rural"]}]}
    SAV = {"S/Data/Original/persons.sav": ["hhid", "Region", "Urban_Rural"],
           "S/Data/Original/household.sav": ["hhid", "Urban_Rural"]}

    def test_a_compared_sav_file_resolves_through_the_lineage_of_its_dta(self):
        found = self.resolve(self.MERGE, self.SAV, [
            {"dataset": "S/Data/Original/persons.sav", "variable": "Urban_Rural"}],
            ["hhid", "Region", "Urban_Rural"])
        self.assertEqual(["Urban_Rural"], found)

    def test_a_column_that_prep_dropped_is_not_taken_as_the_assembled_column(self):
        with self.assertRaisesRegex(reuse_cards.ReuseRefused, "no unique assembled column"):
            self.resolve(self.MERGE, self.SAV, [
                {"dataset": "S/Data/Original/household.sav", "variable": "Urban_Rural"}],
                ["hhid", "Region", "Urban_Rural"])

    def test_a_transformed_column_of_a_compared_sav_file_goes_back_to_find(self):
        assembly = {"master": "persons.dta", "steps": [{
            "n": 1, "operation": "append", "input": "extra.dta",
            "fixes": [{"column": "Urban_Rural"}]}]}
        inventory = {"S/Data/Original/persons.sav": ["Region", "Urban_Rural"],
                     "S/Data/Original/extra.sav": ["Region"]}
        with self.assertRaisesRegex(reuse_cards.ReuseRefused, "changed or overlapping origins"):
            self.resolve(assembly, inventory, [
                {"dataset": "S/Data/Original/persons.sav", "variable": "Urban_Rural"}],
                ["Region", "Urban_Rural"])

    def test_unavailable_gets_unresolved_card_without_find_or_fill(self):
        self.write_assessed(self.assessed(SUBNATID1, "reuse", execution="code"),
                            self.assessed(URBAN, "unavailable"))
        code, lines, remaining = self.run_geo(None, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], remaining)
        self.assertIn("No usable source identified", text)
        self.assertIn("Unresolved: approval is unavailable", text)
        self.assertEqual("no_source", self.task("urban")["origin"])
        self.assertTrue((self.current("urban") / reuse_cards.ASSESSMENT_NAME).is_file())
        # Added (2026-10-22, reuse review fix): the LOGIC line comes from the
        # assessment, because no Find ran.
        self.assertIn("LOGIC      the reuse assessment found no usable source, and no Find ran",
                      text)
        self.assertNotIn("the find found no column", text)

    def test_an_unresolved_assessment_gives_its_own_logic_line(self):
        """Added (2026-10-22, reuse review fix)."""
        self.write_assessed(self.assessed(SUBNATID1, "reuse", execution="code"),
                            self.assessed(URBAN, "unresolved"))
        code, lines, _ = self.run_geo(None, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("LOGIC      the reuse assessment needs more evidence, and no Find ran", text)
        self.assertNotIn("the find found no column", text)

    def test_a_no_source_card_of_a_find_keeps_its_logic_line(self):
        """Added (2026-10-22, reuse review fix): the other direction. A Find
        that marks urban no_source gives the LOGIC line of before."""
        script = Script()
        script.no_source.add("urban")
        code, lines, _ = self.run_geo(script, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("LOGIC      no source: the find found no column for this variable", text)
        self.assertNotIn("the reuse assessment", text)

    def test_recoded_reuse_passes_explicit_code_map_to_fill(self):
        entry = self.assessed(URBAN, "reuse_recoded")
        entry["assessment"]["adjustments"] = [{"kind": "recode", "description": "Codes moved.",
            "code_map": [{"reference_code": 1, "target_codes": [10]}]}]
        self.write_assessed(self.assessed(SUBNATID1, "reuse", execution="code"), entry)
        script = Script()
        code, lines, _ = self.run_geo(script, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_fill_task"], [item["kind"] for item in script.sessions])
        context = script.sessions[0]["opening"]["evidence"]["shortlist"]["urban"]["reuse_context"]
        self.assertEqual([10], context["recommendation"]["adjustments"][0]["code_map"][0]["target_codes"])
        self.assertIn("Reuse with changed response codes", "\n".join(lines))

    def test_ambiguous_assembled_source_returns_to_find(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        plan, _ = reuse_cards.load_plan(self.survey)
        plan.source_inventory["other/another.dta"] = ["Region"]
        with mock.patch("column_lineage.inspect_column_lineage", side_effect=ValueError):
            found, refused = reuse_cards.assessed_find(self.survey,
                type("Payload", (), {"available_columns": ["Region", "Urban_Rural"]})(),
                plan, ["subnatid1", "urban"])
        self.assertNotIn("subnatid1", found["shortlist"])
        self.assertIn("urban", found["shortlist"])
        self.assertIn("no unique assembled column", refused[0][1])

    def test_source_decision_and_rationale_survive_a_card_revision(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        script = Script()
        code, lines, _ = self.run_geo(script, "s", "Use these labels.", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual("card-conversation", self.task("subnatid1")["agent"])
        saved = self.current("subnatid1") / reuse_cards.ASSESSMENT_NAME
        self.assertTrue(saved.is_file())
        self.assertEqual("fill", json.loads(saved.read_text())["assessment"]["route"])

    def test_reference_raw_and_document_changes_invalidate_assessment(self):
        # CHANGED (2026-10-22, reuse review fix): a changed input of a paid
        # assessment no longer drops the plan. The plan loads with one flag
        # note that names the file, and the variable that cites the file
        # gets a flag. Before, the test asserted STALE_LINE. Owner,
        # 2026-10-22: "we have tokens, we dont want to waste time".
        path = self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        document = self.do_file.parent / "questionnaire.txt"
        document.write_text("original question")
        relative = document.relative_to(self.root).as_posix()
        data = json.loads(path.read_text())
        data["assessment_inputs"]["files"] = [{"side": "reference", "path": relative,
            "sha256": hashlib.sha256(document.read_bytes()).hexdigest()}]
        data["variables"][0]["cited_inputs"] = [{"side": "reference", "path": relative}]
        data["variables"][1]["cited_inputs"] = []
        path.write_text(json.dumps(data))
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertEqual(([], None), (plan.notes, problem))
        document.write_text("changed question")
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNone(problem)
        self.assertEqual(1, len(plan.notes))
        self.assertIn(f"the reference file {relative}", plan.notes[0][1])
        self.assertEqual([f"The reference file {relative} changed after the reuse assessment."],
                         plan.assessed["subnatid1"]["assessment"]["flags"])
        self.assertNotIn("flags", plan.assessed["urban"]["assessment"])

    def test_an_added_questionnaire_makes_the_assessment_stale(self):
        # CHANGED (2026-10-22, reuse review fix): the folder lists left the
        # key of the plan, so a new questionnaire that the assessment did not
        # read changes nothing: the plan loads with no flag. Before, the test
        # asserted STALE_LINE after the new file.
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        directory = self.raw.parent.parent.parent / "Doc" / "Questionnaires"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "new-questionnaire.txt").write_text("New question")
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNone(problem)
        self.assertEqual([], plan.notes)
        self.assertEqual({"subnatid1", "urban"}, set(plan.assessed))

    def test_a_changed_raw_file_keeps_the_assessed_plan_with_a_flag_and_no_code_card(self):
        self.write_assessed(self.assessed(SUBNATID1, "reuse", execution="code"), self.assessed(URBAN))
        plan, _ = reuse_cards.load_plan(self.survey)
        self.assertEqual({"subnatid1"}, set(plan.cards))
        self.raw.write_bytes(self.raw.read_bytes() + b"\0")
        reuse_cards._HASHES.clear()
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNone(problem)
        self.assertEqual({}, plan.cards)
        self.assertEqual({"subnatid1", "urban"}, set(plan.assessed))
        self.assertIn("changed after the reuse assessment",
                      plan.assessed["urban"]["assessment"]["flags"][0])

    def test_a_free_plan_with_a_changed_raw_file_is_still_out_of_date(self):
        self.write_plan(SUBNATID1, URBAN, raw_sha="0" * 64)
        self.assertEqual((None, reuse_cards.STALE_LINE), reuse_cards.load_plan(self.survey))

    def test_the_run_shows_the_changed_input_once_and_flags_the_card(self):
        path = self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        data = json.loads(path.read_text())
        data["reference"]["sha256"] = "0" * 64
        path.write_text(json.dumps(data))
        script = Script()
        code, lines, _ = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count("The inputs of the reuse assessment changed"))
        # CHANGED (2026-11-04, card spacing): the flag of each card wraps at
        # 72 columns, so the test counts in the words with one space between
        # two words. It counted in the screen text, where the words were on
        # one line. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertEqual(2, " ".join(text.split()).count("changed after the reuse assessment."))
        self.assertEqual(["section_fill_task"], [item["kind"] for item in script.sessions])

    def test_reference_can_live_in_another_parent_folder(self):
        path = self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        reference_root = self.root / "different-location"
        relative = self.do_file.relative_to(self.root)
        moved = reference_root / relative
        moved.parent.mkdir(parents=True)
        self.do_file.rename(moved)
        data = json.loads(path.read_text())
        data["reference"]["root"] = str(reference_root)
        data["assessment_inputs"]["files"] = [{"side": "reference", "path": relative.as_posix(),
            "sha256": hashlib.sha256(moved.read_bytes()).hexdigest()}]
        path.write_text(json.dumps(data))
        self.assertIsNotNone(reuse_cards.load_plan(self.survey)[0])

    # Added (2026-10-22, reuse review fix): a held reuse record gives one dim
    # line, the run goes on, and the next run writes the record.
    def held_record(self):
        import section_session
        original = section_session._atomic_json

        def write(path, value, *, root):
            if Path(path).name == reuse_cards.ASSESSMENT_NAME:
                raise PermissionError("the file is held (invented)")
            return original(path, value, root=root)
        return mock.patch.object(section_session, "_atomic_json", side_effect=write)

    def test_a_held_record_after_fill_does_not_stop_the_run_and_the_rerun_writes_it(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        script = Script()
        with self.held_record():
            code, lines, _ = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("urban: the run could not save the reuse record", text)
        self.assertFalse((self.current("urban") / reuse_cards.ASSESSMENT_NAME).exists())
        self.assertEqual([], [path.name for path in self.current("urban").iterdir()
                              if path.suffix == ".tmp"])
        code, second, _ = self.run_geo(None)
        self.assertEqual(0, code, "\n".join(second))
        for variable in ("subnatid1", "urban"):
            self.assertTrue((self.current(variable) / reuse_cards.ASSESSMENT_NAME).is_file())

    def test_a_held_record_of_a_reused_code_card_does_not_stop_the_run(self):
        self.write_assessed(self.assessed(SUBNATID1, "reuse", execution="code"),
                            self.assessed(URBAN, "unavailable"))
        with self.held_record():
            code, lines, _ = self.run_geo(None, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("subnatid1: the run could not save the reuse record", text)
        self.assertFalse((self.current("subnatid1") / reuse_cards.ASSESSMENT_NAME).exists())
        code, second, _ = self.run_geo(None)
        self.assertEqual(0, code, "\n".join(second))
        self.assertTrue((self.current("subnatid1") / reuse_cards.ASSESSMENT_NAME).is_file())

    def test_an_attempt_from_before_the_plan_gets_no_record(self):
        self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        plan, _ = reuse_cards.load_plan(self.survey)
        attempt = self.root / "attempt"
        attempt.mkdir()
        for started, expected in (("2026-10-06T23:59:59+00:00", False),
                                  ("2026-10-07T00:00:01.5+00:00", True)):
            (attempt / "task.json").write_text(json.dumps({"started_at_utc": started}))
            self.assertEqual(expected, reuse_cards.record_missing(attempt, plan, "urban"))
        (attempt / "task.json").write_text(json.dumps({
            "started_at_utc": "2026-10-08T00:00:00+00:00", "plan_entry_sha256": "other"}))
        self.assertFalse(reuse_cards.record_missing(attempt, plan, "urban"))
        self.assertFalse(reuse_cards.record_missing(attempt, plan, "not_assessed"))

    # Added (2026-10-22, reuse review fix): the reference folder of an
    # assessed plan is relative to the target's folder, and a plan with
    # another computer's absolute folder finds the reference again.
    def with_root(self, root):
        path = self.write_assessed(self.assessed(SUBNATID1), self.assessed(URBAN))
        data = json.loads(path.read_text())
        data["reference"]["root"] = root
        path.write_text(json.dumps(data))
        return path

    def test_a_relative_reference_folder_loads_with_no_line(self):
        self.with_root(".")
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNone(problem)
        self.assertEqual([], plan.notes)

    def test_another_computers_folder_finds_the_reference_and_rewrites_the_record(self):
        path = self.with_root("C:/Users/other/OneDrive/surveys")
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNone(problem)
        self.assertEqual(1, len(plan.notes))
        self.assertEqual("dim", plan.notes[0][0])
        self.assertIn(f"found the reference survey in {self.root}", plan.notes[0][1])
        self.assertEqual({"subnatid1", "urban"}, set(plan.assessed))
        self.assertEqual(".", json.loads(path.read_text())["reference"]["root"])
        again, _ = reuse_cards.load_plan(self.survey)
        self.assertEqual([], again.notes)

    def test_a_changed_do_file_in_the_target_folder_is_not_taken_as_the_reference(self):
        path = self.with_root("C:/Users/other/OneDrive/surveys")
        self.do_file.write_text("*<_urban_>\n\tgen urban = 2\n*</_urban_>\n", encoding="utf-8")
        reuse_cards._HASHES.clear()
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNone(problem)
        self.assertEqual(["flag"], [kind for kind, _text in plan.notes])
        self.assertEqual("C:/Users/other/OneDrive/surveys",
                         json.loads(path.read_text())["reference"]["root"])



class AssessedPlanTests(__import__("test_compare_plan").PlanCase):
    def test_reference_packet_keeps_helper_definitions_and_later_cleanup_code(self):
        result = self.compare()
        weight = next(entry for entry in result.variables if entry["variable"] == "weight_q")
        self.assertTrue(any("hlpr_wgt" in line["code"]
                            for helper in weight["reference_logic"]["helper_code"]
                            for line in helper["lines"]))
        education = next(entry for entry in result.variables if entry["variable"] == "educat7")
        self.assertTrue(education["reference_logic"]["later_code"])

    def assessment(self, result, *, variable="urban", route="reuse"):
        decisions = []
        for entry in result.variables:
            if entry["class"] == "built_by_code":
                continue
            alignments = []
            for source in entry["inputs"]:
                record = next((row for row in result.comparison.records
                               if row.id == source.get("record")), None)
                if record is not None and record.reference is not None:
                    alignments.append({"reference": {"dataset": record.reference.file(),
                        "variable": record.reference.name},
                        "target": [{"dataset": record.new.file(), "variable": record.new.name}]
                                  if record.new is not None else [],
                        "relationship": "equivalent", "role": source.get("role", "value"), "evidence": []})
            decisions.append({"variable": entry["variable"],
                "route": route if entry["variable"] == variable else "find_fill",
                "reason": "Equivalent question meaning.", "source_alignments": alignments,
                "adjustments": [], "evidence": [], "gaps": []})
        return {"schema": "gld-reuse-assessment/1", "input_revision": "test",
                "recommendation": "Reuse with listed edits.", "variables": decisions,
                "new_source_review": [], "shared_setup": []}

    def test_semantic_decision_overrides_heuristic_without_claiming_executable_support(self):
        def change(frame, labels, values):
            labels["Urban_Rural"] = "Settlement residence category"
            frame["Urban_Rural"] = 1.0
            return frame
        result = self.compare(change)
        old = next(entry for entry in result.variables if entry["variable"] == "urban")
        self.assertIn(old["class"], {"redo", "review"})
        assessment = self.assessment(result)
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        entry = next(entry for entry in result.variables if entry["variable"] == "urban")
        self.assertEqual("reuse", entry["assessment"]["route"])
        # The fixture has no gold file for the fidelity gate. This is Fill,
        # not a semantic rebuild and not an unverified executable code card.
        self.assertEqual("fill", entry["execution_route"])
        self.assertEqual("agent", entry["card"]["source"])
        self.assertIn("fidelity gate", entry["card"]["why"])
        self.assertEqual("Urban_Rural", entry["card"]["draft"]["new_source"])

    def test_wrong_reference_dataset_never_qualifies_a_same_named_column_for_translation(self):
        result = self.compare()
        assessment = self.assessment(result)
        entry = next(row for row in assessment["variables"] if row["variable"] == "urban")
        entry["source_alignments"][0]["reference"]["dataset"] = "wrong-module.dta"
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        entry = next(row for row in result.variables if row["variable"] == "urban")
        self.assertEqual("fill", entry["execution_route"])
        self.assertIsNone(entry["card"]["draft"])

    def test_recoded_reuse_keeps_mapping_and_never_blindly_copies_reference_codes(self):
        result = self.compare()
        assessment = self.assessment(result, route="reuse_recoded")
        entry = next(row for row in assessment["variables"] if row["variable"] == "urban")
        entry["adjustments"] = [{"kind": "recode", "description": "1 became 10.",
            "code_map": [{"reference_code": 1, "target_codes": [10]}]}]
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        entry = next(row for row in result.variables if row["variable"] == "urban")
        self.assertEqual("fill", entry["execution_route"])
        self.assertIsNone(entry["card"]["draft"])
        self.assertEqual(10, entry["assessment"]["adjustments"][0]["code_map"][0]["target_codes"][0])
        report = compare_plan.report_text(result, "today")
        self.assertIn("No variable is approved by this assessment", report)
        self.assertIn("reuse_recoded", report)

    def test_the_report_shows_the_flags_of_a_decision(self):
        """Added (2026-10-22, reuse review fix): a flag of a check of
        evidence shows in report.md, and a decision with no flag shows none."""
        result = self.compare()
        assessment = self.assessment(result)
        entry = next(row for row in assessment["variables"] if row["variable"] == "urban")
        entry["flags"] = ["Cites page 4 of target-q1, which the session did not read."]
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        report = compare_plan.report_text(result, "today")
        self.assertIn("- Flag: Cites page 4 of target-q1, which the session did not read.", report)
        self.assertEqual(1, report.count("- Flag:"))

    # Added (2026-10-22, reuse review fix): the code card, the added source
    # and the findings of an assessed reuse. The gold file and the household
    # file are invented.
    def gold_pair(self, layout=None, **options):
        from test_compare_translate import write_harmonized
        pair = fx.make_pair(self.root)
        if layout is not None:
            layout(pair)
        write_harmonized(pair, **options)
        return fx.run_compare(pair)

    def urban(self, result):
        return next(row for row in result.variables if row["variable"] == "urban")

    def test_a_plain_reuse_keeps_its_code_card_and_no_flag(self):
        result = self.gold_pair()
        compare_plan.apply_assessment(result, self.assessment(result), packet={"_input_files": []})
        self.assertEqual("code", self.urban(result)["card"]["source"])
        self.assertNotIn("flags", self.urban(result)["assessment"])

    def test_a_reuse_that_adds_a_source_goes_to_fill_with_a_flag(self):
        result = self.gold_pair()
        assessment = self.assessment(result)
        row = next(item for item in assessment["variables"] if item["variable"] == "urban")
        dataset = row["source_alignments"][0]["target"][0]["dataset"]
        row["source_alignments"].append({"reference": None, "role": "condition",
            "target": [{"dataset": dataset, "variable": "Relationship"}],
            "relationship": "equivalent", "evidence": []})
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        entry = self.urban(result)
        self.assertEqual(("fill", "agent"), (entry["execution_route"], entry["card"]["source"]))
        self.assertEqual(["The decision adds the source Relationship, which the previous "
                          "construction does not read. Fill writes the construction."],
                         entry["assessment"]["flags"])

    def test_a_renamed_reuse_with_adjusted_sources_goes_to_fill_with_a_flag(self):
        result = self.gold_pair()
        assessment = self.assessment(result, route="reuse_renamed")
        row = next(item for item in assessment["variables"] if item["variable"] == "urban")
        row["source_alignments"][0]["relationship"] = "equivalent_with_adjustments"
        row["adjustments"] = [{"kind": "rename", "description": "Invented rename."}]
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        entry = self.urban(result)
        self.assertEqual("fill", entry["execution_route"])
        self.assertIn("The decision says that a source needs adjustments. "
                      "Fill writes the construction.", entry["assessment"]["flags"])

    def findings(self, assessment, disposition, affected):
        assessment["new_source_review"] = [{
            "source": {"dataset": "person_2031.dta", "variable": "SettlementType"},
            "disposition": disposition, "affected_variables": affected,
            "reason": "Invented reason.", "evidence": []}]
        assessment["shared_setup"] = [{"kind": "assembly", "description": "Invented setup.",
                                       "affected_variables": affected, "evidence": []}]
        return assessment

    def test_a_better_source_on_a_reuse_route_is_attached_and_flagged(self):
        result = self.gold_pair()
        assessment = self.findings(self.assessment(result), "better_source", ["urban"])
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        decision = self.urban(result)["assessment"]
        self.assertEqual("SettlementType", decision["new_sources"][0]["source"]["variable"])
        self.assertEqual([{"kind": "assembly", "description": "Invented setup."}],
                         decision["shared_setup"])
        self.assertEqual(1, len(decision["flags"]))
        self.assertIn("names a better source for this variable: SettlementType",
                      decision["flags"][0])
        # CHANGED (2026-10-27, from the comparison to the run): a better
        # source sends the variable to Fill with the new column, so it gets
        # no code card. The test asserted the card source "code".
        self.assertEqual(("agent", "fill", True),
                         (self.urban(result)["card"]["source"],
                          self.urban(result)["execution_route"],
                          self.urban(result)["new_source"]))

    def test_a_finding_of_another_variable_is_not_attached(self):
        result = self.gold_pair()
        assessment = self.findings(self.assessment(result), "better_source", ["male"])
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        decision = self.urban(result)["assessment"]
        self.assertNotIn("new_sources", decision)
        self.assertNotIn("shared_setup", decision)
        self.assertNotIn("flags", decision)

    def test_a_better_source_on_a_fill_route_is_attached_with_no_flag(self):
        result = self.gold_pair()
        assessment = self.findings(self.assessment(result, route="fill"), "better_source", ["urban"])
        compare_plan.apply_assessment(result, assessment, packet={"_input_files": []})
        decision = self.urban(result)["assessment"]
        self.assertIn("new_sources", decision)
        self.assertNotIn("flags", decision)

    def test_a_name_in_two_reference_files_keeps_the_code_card(self):
        import pyreadstat

        def household(pair):
            for master, year in ((pair.ref_master, fx.REF_YEAR), (pair.new_master, fx.NEW_YEAR)):
                stata = master / "Data" / "Stata"
                frame, _meta = pyreadstat.read_dta(str(stata / f"person_{year}.dta"))
                fx.write_dta(frame[["HH_ID", "Urban_Rural"]].drop_duplicates("HH_ID"),
                             stata / f"household_{year}.dta", {"Urban_Rural": "Urban or rural"},
                             {"Urban_Rural": {1: "Urban", 2: "Rural"}})
        result = self.gold_pair(household)
        self.assertEqual(2, sum(1 for record in result.comparison.records
                                if record.reference is not None
                                and record.reference.name == "Urban_Rural"))
        self.assertEqual("code", self.urban(result)["card"]["source"])
        compare_plan.apply_assessment(result, self.assessment(result), packet={"_input_files": []})
        self.assertEqual(("code", "code"), (self.urban(result)["card"]["source"],
                                            self.urban(result)["execution_route"]))

    def test_the_fidelity_gate_still_refuses_an_assessed_reuse(self):
        result = self.gold_pair(flip=20)
        male = next(row for row in result.variables if row["variable"] == "male")
        self.assertEqual("agent", male["card"]["source"])
        compare_plan.apply_assessment(result, self.assessment(result, variable="male"),
                                      packet={"_input_files": []})
        male = next(row for row in result.variables if row["variable"] == "male")
        self.assertEqual(("agent", "fill"), (male["card"]["source"], male["execution_route"]))
