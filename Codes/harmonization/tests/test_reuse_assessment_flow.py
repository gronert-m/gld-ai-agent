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
        self.assertEqual(2, text.count("changed after the reuse assessment."))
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
