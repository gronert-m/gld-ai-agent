"""Real tiny DTA outputs, real workbook builds, scripted model responses."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import openpyxl
import pandas as pd
import pyreadstat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assembled_applicability as aa
import variable_applicability as va
import workbook_metadata as wm
from test_workbook_metadata import write_book


class Adapter:
    def __init__(self, answers=None):
        self.config = SimpleNamespace(model=SimpleNamespace(id="assembly-test"))
        self.packets = []
        self.answers = list(answers) if answers is not None else None

    def classify(self, packet):
        self.packets.append(packet)
        acceptances = [{"concept": "age", "variable": "age", "certainty": "sure",
                        "evidence": "Actual output label: Age in years",
                        "companions": [], "also_plausible": []}]
        if self.answers is not None:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            acceptances = answer
        return SimpleNamespace(valid=True, errors=(), obj={"acceptances": acceptances})

    def attribution(self):
        return {"provider": "test"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class AssembledTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.survey = self.root / "TST_2026_LFS"
        self.survey.mkdir()
        self.metadata = self.survey / "Work" / "harmonization-readiness" / "metadata"
        self.metadata.mkdir(parents=True)
        self.datasets = self.metadata / "assembly" / "datasets"
        self.datasets.mkdir(parents=True)
        self.schema = self.root / "schema"
        self.schema.mkdir()
        (self.schema / "VAR-age.md").write_text(
            "---\nvariable_name: age\nmodule_id: demography\ncanonical_label: Age in years\n"
            "mapping_role: atomic\ndata_type: numeric_continuous\n---\n"
            "Age in completed years.\n", encoding="utf-8")
        self.raw_book = self.survey / "Work" / "varprofile" / "raw_harmonizer_workbook.xlsx"
        self.raw_book.parent.mkdir(parents=True)
        write_book(self.raw_book)

    def output(self, identity, sources=None, labels=None):
        sources = sources or [identity + "_raw.dta"]
        path = self.datasets / (identity + ".dta")
        frame = pd.DataFrame({"age": [float(n) for n in range(100)],
                              "income": [n + 0.5 for n in range(100)]})
        pyreadstat.write_dta(frame, str(path), column_labels={"age": "Age in years", "income": "Income"})
        lineage = {column: [{"dataset": source, "variable": column,
                             "variable_label": (labels[index] if column == "age" and labels else
                                                "Age in years" if column == "age" else "Income")}
                            for index, source in enumerate(sources)] for column in frame.columns}
        return {"id": identity, "path": str(path), "rows": len(frame),
                "columns": list(frame.columns), "sha256": digest(path),
                "sources": sources, "lineage": lineage}

    def run_outputs(self, outputs, adapter=None):
        return aa.run(self.survey, self.metadata, {"status": "assembled", "outputs": outputs},
                      adapter or Adapter(), schema_root=self.schema)

    def rows(self, workbook):
        book = openpyxl.load_workbook(workbook)
        try:
            sheet = book["raw_variable_profile"]
            columns = [cell.value for cell in sheet[1]]
            return [dict(zip(columns, row)) for row in sheet.iter_rows(min_row=2, values_only=True)]
        finally:
            book.close()

    def test_each_output_reopens_age_and_raw_workbook_is_untouched(self):
        outputs = [self.output("january"), self.output("february")]
        adapter = Adapter()
        before = self.raw_book.read_bytes()
        result = self.run_outputs(outputs, adapter)
        self.assertEqual("complete", result["status"], result["issues"])
        self.assertEqual(2, len(adapter.packets))
        self.assertEqual(before, self.raw_book.read_bytes())
        self.assertEqual("assembled-varprofile", Path(result["workbook"]).parent.parent.name)
        for entry in result["outputs"]:
            self.assertEqual(1, entry["counts"]["closed"])
            self.assertEqual(1, entry["counts"]["datasets"])
            self.assertEqual([], entry["result"]["skipped_datasets"])
            acceptance = entry["result"]["concepts"][0]["acceptance"]
            self.assertEqual(entry["dataset"], acceptance["dataset"])
        ages = [row for row in self.rows(result["workbook"]) if row["variable"] == "age"]
        self.assertEqual(2, len(ages))
        self.assertTrue(all(row["selected_gld_target"] == "age" for row in ages))
        markdown = (self.metadata / aa.REPORT_MARKDOWN).read_text()
        self.assertIn("| january | complete | 1 | 0 | 0 |", markdown)
        self.assertIn("| february | complete | 1 | 0 | 0 |", markdown)
        self.assertIn("../assembled-varprofile/output/", markdown)
        self.assertIn("raw-data workbook was not changed", markdown)

    def test_appended_samples_keep_both_origins_and_conflicting_labels_are_unsure(self):
        output = self.output("persons", ["men.dta", "women.dta"], ["Age last birthday", "Age at marriage"])
        result = self.run_outputs([output])
        self.assertEqual("complete", result["status"], result["issues"])
        report = result["outputs"][0]["result"]
        acceptance = report["concepts"][0]["acceptance"]
        self.assertEqual("persons.dta", acceptance["dataset"])
        self.assertEqual(["men.dta", "women.dta"], [o["dataset"] for o in acceptance["source_contributors"]])
        self.assertEqual("unsure", acceptance["certainty"])
        self.assertEqual(1, report["counts"]["provisional"])
        self.assertEqual(0, report["counts"]["closed"])
        markdown = Path(result["outputs"][0]["reports"]["lineage"]).read_text()
        self.assertIn("men.dta / age", markdown)
        self.assertIn("women.dta / age", markdown)
        self.assertIn("not separate raw-variable approvals", markdown)
        book = openpyxl.load_workbook(result["workbook"])
        try:
            audit = list(book[aa.LINEAGE_SHEET].values)
            origins = [row[3] for row in audit[1:] if row[2] == "age"]
            self.assertEqual(["men.dta", "women.dta"], origins)
        finally:
            book.close()

    def test_companion_label_conflicts_also_require_review(self):
        output = self.output("persons", ["men.dta", "women.dta"])
        output["path"] = Path(output["path"])
        output["lineage"]["income"][1]["variable_label"] = "Income reference period"
        result = {"concepts": [{"concept": "age", "status": "closed", "acceptance": {
            "variable": "age", "certainty": "sure", "companions": ["income"]}}], "counts": {}}
        acceptance = aa._attach_lineage(result, output)[0]
        self.assertEqual("unsure", acceptance["certainty"])
        self.assertIn("companion income", acceptance["lineage_review"])

    def test_blocked_missing_empty_and_stale_outputs_refuse_all_model_calls(self):
        output = self.output("persons")
        cases = [{"status": "blocked", "outputs": [output]},
                 {"status": "assembled", "outputs": []},
                 {"status": "assembled", "outputs": [{**output, "path": str(self.datasets / "gone.dta")}]},
                 {"status": "assembled", "outputs": [{**output, "sha256": "0" * 64}]},
                 {"status": "assembled", "outputs": [{**output, "rows": 0}]}]
        adapter = Adapter()
        for assembly in cases:
            with self.subTest(assembly=assembly):
                result = aa.run(self.survey, self.metadata, assembly, adapter, schema_root=self.schema)
                self.assertEqual("failed", result["status"])
                self.assertIsNone(result["workbook"])
        self.assertEqual([], adapter.packets)

    def test_failed_new_assembly_invalidates_old_matching_report_but_keeps_workbook(self):
        output = self.output("persons")
        first = self.run_outputs([output])
        book = Path(first["workbook"])
        before = book.read_bytes()
        sidecar = Path(first["outputs"][0]["reports"]["json"])
        self.assertTrue(sidecar.is_file())
        result = aa.run(self.survey, self.metadata, {"status": "blocked"}, Adapter())
        self.assertEqual("failed", result["status"])
        self.assertFalse(sidecar.exists())
        self.assertEqual(before, book.read_bytes())
        self.assertIsNone(json.loads((self.metadata / aa.REPORT_NAME).read_text())["workbook"])
        markdown = (self.metadata / aa.REPORT_MARKDOWN).read_text()
        self.assertIn("Status: **failed**", markdown)
        self.assertIn("assembly has not successfully published", markdown)
        self.assertNotIn("Open workbook", markdown)

    def test_existing_human_review_in_assembled_workbook_survives_refresh(self):
        output = self.output("persons")
        first = self.run_outputs([output])
        book = openpyxl.load_workbook(first["workbook"])
        sheet = book["raw_variable_profile"]
        headers = {cell.value: cell.column for cell in sheet[1]}
        for row in range(2, sheet.max_row + 1):
            if sheet.cell(row, headers["variable"]).value == "age":
                sheet.cell(row, headers["harmonizer_review_status"]).value = "approved"
                sheet.cell(row, headers["harmonizer_note"]).value = "Human reviewed both samples"
        book.save(first["workbook"])
        book.close()
        result = self.run_outputs([output])
        age = next(row for row in self.rows(result["workbook"]) if row["variable"] == "age")
        self.assertEqual("approved", age["harmonizer_review_status"])
        self.assertEqual("Human reviewed both samples", age["harmonizer_note"])

    def test_actual_labels_only_no_recovery_from_raw_do_file(self):
        output = self.output("persons")
        (self.survey / "labels.do").write_text('label var income "FAKE RAW LABEL"\n')
        adapter = Adapter()
        result = self.run_outputs([output], adapter)
        self.assertEqual("complete", result["status"], result["issues"])
        self.assertNotIn("FAKE RAW LABEL", str(adapter.packets))
        profile = json.loads((self.metadata / "assembled-applicability" / "persons" /
                              "variable_completeness.json").read_text())
        self.assertEqual([], profile["command_files_read"])
        self.assertEqual("published_assembly_with_workbook_overlay", profile["label_scope"])

    def test_source_change_during_model_call_prevents_workbook_publication(self):
        output = self.output("persons")
        adapter = Adapter()
        original = adapter.classify

        def mutate(packet):
            response = original(packet)
            with Path(output["path"]).open("ab") as handle:
                handle.write(b"changed")
            return response

        adapter.classify = mutate
        result = self.run_outputs([output], adapter)
        self.assertEqual("failed", result["status"])
        self.assertIsNone(result["workbook"])
        self.assertIn("changed during applicability", str(result["issues"]))
        self.assertFalse((self.metadata / "assembled-applicability" / "persons" /
                          va.SIDECAR_JSON).exists())

    def test_stale_manifest_and_duplicate_output_names_are_rejected(self):
        output = self.output("persons")
        manifest = self.metadata / "manifest.json"
        manifest.write_text("{}")
        adapter = Adapter()
        result = aa.run(self.survey, self.metadata,
                        {"status": "assembled", "outputs": [output],
                         "manifest_path": str(manifest), "manifest_sha256": "0" * 64},
                        adapter, schema_root=self.schema)
        self.assertEqual("failed", result["status"])
        result = self.run_outputs([output, {**output, "id": "another"}], adapter)
        self.assertEqual("failed", result["status"])
        self.assertEqual([], adapter.packets)

    def test_absent_current_match_retires_old_machine_proposal_for_review(self):
        output = self.output("persons")
        first = self.run_outputs([output])
        (self.metadata / "assembled-applicability" / "persons" / va.CACHE_NAME).unlink()
        result = self.run_outputs([output], Adapter([[]]))
        self.assertEqual("complete", result["status"], result["issues"])
        age = next(row for row in self.rows(result["workbook"]) if row["variable"] == "age")
        self.assertEqual("needs_review", age["harmonizer_review_status"])
        self.assertEqual("age", age["selected_gld_target"])
        self.assertIn("did not confirm the previous suggestion", age["harmonizer_note"])
        self.assertEqual(1, result["changes"]["retired_machine"])

    def test_newer_assembled_review_during_proposal_write_wins(self):
        output = self.output("persons")
        first = self.run_outputs([output])
        workbook = Path(first["workbook"])
        original = aa.workbook_applicability.apply
        updated = []

        def edit_live_book(staged, acceptances):
            outcome = original(staged, acceptances)
            book = openpyxl.load_workbook(workbook)
            book.create_sheet("new_human_notes").append(["Added during matching"])
            book.save(workbook)
            book.close()
            updated.append(workbook.read_bytes())
            return outcome

        with mock.patch.object(aa.workbook_applicability, "apply", side_effect=edit_live_book):
            result = self.run_outputs([output])
        self.assertEqual("failed", result["status"])
        self.assertEqual(updated[0], workbook.read_bytes())
        self.assertIn("newer reviews were kept", str(result["issues"]))

    def test_partial_model_failure_is_reported_as_partial(self):
        result = self.run_outputs([self.output("january"), self.output("february")],
                                  Adapter([[], RuntimeError("provider unavailable")]))
        self.assertEqual("partial", result["status"], result["issues"])
        self.assertTrue(result["workbook"])
        self.assertEqual(["complete", "failed"], [entry["status"] for entry in result["outputs"]])

    def test_real_standalone_assembly_uses_published_filename_and_raw_lineage(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "relationships"))
        import assembly_plan

        source = self.output("persons")
        plan = {"files": [{"file": "persons.dta", "module": "demographics",
                           "observation_unit": "person", "population": "all people",
                           "period": "2026", "disposition": "include",
                           "evidence": "Only delivered person dataset"}],
                "groups": [], "outputs": ["persons.dta"], "issues": []}
        assembly = assembly_plan.execute_plan(plan, self.datasets, self.metadata / "published")
        self.assertEqual("assembled", assembly["status"], assembly["issues"])
        result = aa.run(self.survey, self.metadata, assembly, Adapter(), schema_root=self.schema)
        self.assertEqual("complete", result["status"], result["issues"])
        acceptance = result["outputs"][0]["result"]["concepts"][0]["acceptance"]
        self.assertEqual("001_persons.dta", acceptance["dataset"])
        self.assertEqual("persons.dta", acceptance["source_contributors"][0]["dataset"])
        self.assertEqual(source["sha256"], digest(source["path"]))

    def test_active_shortcut_paths_are_persisted_as_durable_paths(self):
        output = self.output("persons")
        alias = self.root / "shortcut"
        alias.symlink_to(self.survey, target_is_directory=True)
        alias_metadata = alias / self.metadata.relative_to(self.survey)
        output["path"] = str(alias / Path(output["path"]).relative_to(self.survey))
        validated = aa._validate_outputs({"status": "assembled", "outputs": [output]})
        self.assertEqual(Path(output["path"]), validated[0]["path"])
        result = aa.run(self.survey, alias_metadata,
                        {"status": "assembled", "outputs": [output]}, Adapter(),
                        schema_root=self.schema, durable_metadata_dir=self.metadata)
        self.assertEqual("complete", result["status"], result["issues"])
        self.assertNotIn(str(alias), json.dumps(result))
        self.assertTrue(Path(result["workbook"]).is_file())
        persisted = json.loads((self.metadata / aa.REPORT_NAME).read_text())
        self.assertEqual(result["workbook"], persisted["workbook"])
        for path in result["outputs"][0]["reports"].values():
            self.assertTrue(Path(path).is_file())

    def unlabeled_output(self, sources=None):
        output = self.output("persons", sources)
        frame = pd.DataFrame({"age": [float(n) for n in range(100)],
                              "region": ["01", "1"] * 50})
        pyreadstat.write_dta(frame, output["path"])
        output.update(columns=list(frame.columns), sha256=digest(output["path"]),
                      lineage={"age": [{"dataset": source, "variable": "raw_age",
                                        "reshape_slot": "1"} for source in output["sources"]],
                               "region": [{"dataset": source, "variable": "raw_region"}
                                          for source in output["sources"]]})
        return output

    def write_labels(self, sources, source="reviewed", age_label="Age in years"):
        variables, categories = [], []
        for dataset in sources:
            variables.extend([[dataset, "raw_age", age_label, "double", source, "", "PRIVATE REVIEW"],
                              [dataset, "raw_region", "Region", "str2", "raw"]])
            categories.extend([[dataset, "raw_region", "01", "North", "string", "reviewed"],
                               [dataset, "raw_region", "1", "South", "string", "reviewed"]])
        write_book(self.raw_book, variables, categories)

    def test_workbook_overlay_uses_renamed_reshaped_lineage_and_typed_categories(self):
        output = self.unlabeled_output()
        self.write_labels(output["sources"])
        before_data, before_book = digest(output["path"]), digest(self.raw_book)
        adapter = Adapter()
        result = self.run_outputs([output], adapter)
        self.assertEqual("complete", result["status"], result["issues"])
        packet = adapter.packets[0]["content"]["text"]
        self.assertIn('"label": "Age in years"', packet)
        self.assertIn("01=North", packet)
        self.assertIn("1=South", packet)
        self.assertIn('"reshape_slot": "1"', packet)
        self.assertNotIn("PRIVATE REVIEW", packet)
        self.assertEqual(before_data, digest(output["path"]))
        self.assertEqual(before_book, digest(self.raw_book))
        acceptance = result["outputs"][0]["result"]["concepts"][0]["acceptance"]
        self.assertEqual("sure", acceptance["certainty"])
        self.assertEqual("reviewed", acceptance["label_metadata"]["age"]["sources"][0]["label_source"])
        self.assertEqual(before_book, result["label_workbook"]["fingerprint"]["sha256"])

    def test_unreviewed_proposal_uncertainty_survives_sure_model_acceptance(self):
        output = self.unlabeled_output()
        self.write_labels(output["sources"], source="proposed (unsure)")
        result = self.run_outputs([output])
        self.assertEqual("complete", result["status"], result["issues"])
        acceptance = result["outputs"][0]["result"]["concepts"][0]["acceptance"]
        self.assertEqual("unsure", acceptance["certainty"])
        self.assertIn("workbook labels are uncertain", acceptance["lineage_review"])
        self.assertEqual(1, result["outputs"][0]["counts"]["provisional"])

    def test_conflicting_workbook_origins_are_not_first_wins(self):
        output = self.unlabeled_output(["men.dta", "women.dta"])
        write_book(self.raw_book, [
            ["men.dta", "raw_age", "Age in years", "double", "raw"],
            ["women.dta", "raw_age", "Age at marriage", "double", "raw"]])
        adapter = Adapter()
        result = self.run_outputs([output], adapter)
        self.assertEqual("complete", result["status"], result["issues"])
        profile = json.loads((self.metadata / "assembled-applicability" / "persons" /
                              "variable_completeness.json").read_text())
        age = next(v for v in profile["variables"] if v["variable"] == "age")
        self.assertIsNone(age["variable_label"])
        self.assertIn("Contributing workbook variable labels conflict.", age["label_metadata"]["issues"])
        self.assertEqual("unsure", result["outputs"][0]["result"]["concepts"][0]["acceptance"]["certainty"])
        self.assertIn("Age at marriage", adapter.packets[0]["content"]["text"])

    def test_category_type_mismatch_is_uncertain_and_not_overlaid(self):
        output = self.unlabeled_output()
        write_book(self.raw_book, [[output["sources"][0], "raw_region", "Region", "byte", "reviewed"]],
                   [[output["sources"][0], "raw_region", 1, "Numeric category", "numeric", "reviewed"]])
        snapshot = wm.load_metadata(self.survey)
        profile = aa._completeness_profile(self.survey, Path(output["path"]))
        overlay = aa._overlay_labels(profile, output, snapshot)
        region = next(v for v in profile["variables"] if v["variable"] == "region")
        self.assertEqual({}, region["value_labels"])
        self.assertTrue(overlay["region"]["uncertain"])
        self.assertIn("Workbook category type differs", str(overlay["region"]["issues"]))

    def test_conflicting_category_origins_are_not_first_wins(self):
        output = self.unlabeled_output(["men.dta", "women.dta"])
        write_book(self.raw_book, [[name, "raw_region", "Region", "str2", "raw"] for name in output["sources"]],
                   [["men.dta", "raw_region", "01", "North", "string", "raw"],
                    ["women.dta", "raw_region", "01", "South", "string", "raw"]])
        profile = aa._completeness_profile(self.survey, Path(output["path"]))
        overlay = aa._overlay_labels(profile, output, wm.load_metadata(self.survey))
        region = next(v for v in profile["variables"] if v["variable"] == "region")
        self.assertEqual({}, region["value_labels"])
        self.assertTrue(overlay["region"]["uncertain"])
        self.assertIn("Contributing workbook category labels conflict.", overlay["region"]["issues"])

    def test_existing_dataset_label_is_preserved_and_workbook_difference_flagged(self):
        output = self.output("persons")
        write_book(self.raw_book, [[output["sources"][0], "age", "Age at marriage", "double", "reviewed"]])
        result = self.run_outputs([output])
        acceptance = result["outputs"][0]["result"]["concepts"][0]["acceptance"]
        self.assertEqual("unsure", acceptance["certainty"])
        profile = json.loads((self.metadata / "assembled-applicability" / "persons" /
                              "variable_completeness.json").read_text())
        age = next(v for v in profile["variables"] if v["variable"] == "age")
        self.assertEqual("Age in years", age["variable_label"])
        self.assertIn("differs from the assembled", str(age["label_metadata"]["issues"]))

    def test_workbook_change_during_matching_invalidates_acceptances(self):
        output = self.unlabeled_output()
        self.write_labels(output["sources"])
        adapter = Adapter()
        original = adapter.classify
        def mutate(packet):
            answer = original(packet)
            self.write_labels(output["sources"], age_label="Age at marriage")
            return answer
        adapter.classify = mutate
        result = self.run_outputs([output], adapter)
        self.assertEqual("failed", result["status"])
        self.assertIsNone(result["workbook"])
        self.assertIn("label workbook changed", str(result["issues"]))
        self.assertFalse((self.metadata / "assembled-applicability" / "persons" / va.SIDECAR_JSON).exists())

    def test_ambiguous_workbooks_block_paid_calls(self):
        output = self.output("persons")
        write_book(self.raw_book.with_name("other_harmonizer_workbook.xlsx"))
        adapter = Adapter()
        result = self.run_outputs([output], adapter)
        self.assertEqual("failed", result["status"])
        self.assertEqual([], adapter.packets)

    def test_explicit_snapshot_stale_before_matching_blocks_paid_calls(self):
        output = self.unlabeled_output()
        self.write_labels(output["sources"])
        snapshot = wm.load_metadata(self.survey)
        self.write_labels(output["sources"], age_label="Age at marriage")
        adapter = Adapter()
        result = aa.run(self.survey, self.metadata, {"status": "assembled", "outputs": [output]},
                        adapter, schema_root=self.schema, workbook_metadata=snapshot)
        self.assertEqual("failed", result["status"])
        self.assertEqual([], adapter.packets)

    def covered_assembly(self, duplicate=False):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "relationships"))
        import assembly_plan
        for name, age_name in (("part.dta", "raw_age"), ("all.dta", "age")):
            pyreadstat.write_dta(pd.DataFrame({"pid": [float(n) for n in range(100)],
                                              age_name: [float(n) for n in range(100)]}),
                                str(self.datasets / name))
        files = [{"file": name, "module": "roster", "observation_unit": "person", "population": "all people",
                  "period": "2026", "role": "population", "disposition": "include", "evidence": "Complete roster"}
                 for name in ("part.dta", "all.dta")]
        files[0].update(disposition="exclude", exclusion_reason="covered_by_combined", covered_by="all.dta",
                        coverage_check="part_covered")
        if duplicate:
            import shutil
            shutil.copy2(self.datasets / "all.dta", self.datasets / "part.dta")
            files[0].pop("covered_by")
            files[0].pop("coverage_check")
            files[0].update(exclusion_reason="duplicate", duplicate_of="all.dta")
        plan = {"schema_version": 2, "files": files, "groups": [], "outputs": ["all.dta"], "issues": [],
                "output_specs": [{"output": "all.dta", "unit": "person", "person_key": ["pid"], "time_key": [],
                                  "weight_columns": [], "design_columns": [], "evidence": "Both complete equivalent rosters",
                                  "population": [{"file": name, "key": ["pid"], "output_key": ["pid"], "constants": {}}
                                                 for name in ("part.dta", "all.dta")]}],
                "coverage_checks": [{"id": "part_covered", "component": "part.dta", "combined": "all.dta",
                                     "component_key": ["pid"], "combined_key": ["pid"], "columns": {"raw_age": "age"},
                                     "not_required": [], "evidence": "Person and age information preserved in combined export"}]}
        if duplicate:
            plan["coverage_checks"] = []
        assembly = assembly_plan.execute_plan(plan, self.datasets, self.metadata / "combined-published")
        self.assertEqual("assembled", assembly["status"], assembly["issues"])
        return assembly

    def test_verified_combined_shortcut_can_use_component_workbook_label(self):
        assembly = self.covered_assembly()
        write_book(self.raw_book, [["part.dta", "raw_age", "Age in years", "double", "reviewed"]])
        adapter = Adapter()
        result = aa.run(self.survey, self.metadata, assembly, adapter, schema_root=self.schema)
        self.assertEqual("complete", result["status"], result["issues"])
        self.assertEqual(["all.dta"], assembly["outputs"][0]["sources"])
        self.assertEqual(["part.dta"], assembly["outputs"][0]["metadata_sources"])
        self.assertIn('"label": "Age in years"', adapter.packets[0]["content"]["text"])
        origins = result["outputs"][0]["result"]["concepts"][0]["acceptance"]["source_contributors"]
        self.assertIn({"dataset": "part.dta", "variable": "raw_age"},
                      [{"dataset": source["dataset"], "variable": source["variable"]} for source in origins])

    def test_invented_or_stale_component_alias_is_rejected_before_matching(self):
        assembly = self.covered_assembly()
        adapter = Adapter()
        assembly["coverage_checks"][0]["source_fingerprints"]["part.dta"]["sha256"] = "0" * 64
        result = aa.run(self.survey, self.metadata, assembly, adapter, schema_root=self.schema)
        self.assertEqual("failed", result["status"])
        self.assertEqual([], adapter.packets)
        self.assertIn("verified combined-file coverage", str(result["issues"]))

    def test_verified_duplicate_alias_keeps_completed_workbook_label(self):
        assembly = self.covered_assembly(duplicate=True)
        write_book(self.raw_book, [["part.dta", "age", "Age in years", "double", "reviewed"]])
        adapter = Adapter()
        result = aa.run(self.survey, self.metadata, assembly, adapter, schema_root=self.schema)
        self.assertEqual("complete", result["status"], result["issues"])
        self.assertEqual(["part.dta"], assembly["outputs"][0]["metadata_sources"])
        self.assertIn('"label": "Age in years"', adapter.packets[0]["content"]["text"])
        assembly["source_fingerprints"]["part.dta"] = {"sha256": "0" * 64, "size": 100}
        stale = Adapter()
        result = aa.run(self.survey, self.metadata, assembly, stale, schema_root=self.schema)
        self.assertEqual("failed", result["status"])
        self.assertEqual([], stale.packets)


if __name__ == "__main__":
    unittest.main()
