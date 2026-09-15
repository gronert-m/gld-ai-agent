"""Reference program + both raw years through the actual agent tool dispatch."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import readiness_chat as chat


PROGRAM = '''use "person2022.dta", clear
* q_educ is the previous name; preserve this comment.
generate educat7 = .
replace educat7 = q_educ if age >= 15
generate educat5 = educat7
label variable educat7 "q_educ education label"
generate lstatus = .
replace lstatus = 1 if q_work == 1
replace lstatus = 2 if q_work == 2 & q_search == 1 & q_available == 1
label variable lstatus "Labor force status"
generate remittances = q_income
'''


def snapshot(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


class TestReuseChat(unittest.TestCase):
    def setUp(self):
        import pandas as pd
        import pyreadstat

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.country = Path(self.tmp.name) / "GEO"
        self.current = self.country / "GEO_2023_LFS"
        self.reference = self.country / "GEO_2022_LFS"
        for folder in (self.current, self.reference):
            (folder / "Data/Stata").mkdir(parents=True)
            (folder / "Programs").mkdir()
        self.program = self.reference / "Programs/harmonize.do"
        self.program.write_text(PROGRAM)
        pyreadstat.write_dta(pd.DataFrame({"q_educ": [1., 2.], "age": [20., 30.],
                "q_work": [1., 2.], "q_search": [1., 1.], "q_available": [1., 1.],
                "q_income": [987654321., 123456789.]}),
            str(self.reference / "Data/Stata/person2022.dta"),
            column_labels={"q_educ": "Highest completed education", "age": "Age",
                "q_work": "Worked last week", "q_search": "Sought employment",
                "q_available": "Available for work", "q_income": "Remittances from abroad"},
            variable_value_labels={"q_educ": {1: "Primary", 2: "Secondary"}})
        pyreadstat.write_dta(pd.DataFrame({"educ_level": [1., 2.], "age": [21., 31.],
                "activity_status": [1., 2.]}),
            str(self.current / "Data/Stata/person2023.dta"),
            column_labels={"educ_level": "Highest completed education", "age": "Age",
                "activity_status": "Labor force status"},
            variable_value_labels={"educ_level": {1: "Primary", 2: "Secondary"},
                "activity_status": {1: "Employed", 2: "Unemployed"}})
        self.schemas, self.dispatch = chat.build_tools(None, None, survey_root=self.current)
        found = json.loads(self.dispatch("find_related_surveys", {}))
        self.reference_id = found["surveys"][0]["reference"]

    def args(self, **kwargs):
        return {"current_path": "Data/Stata/person2023.dta", "reference": self.reference_id,
                "reference_path": "Data/Stata/person2022.dta", "do_file": "Programs/harmonize.do", **kwargs}

    def call(self, name="assess_do_file_reuse", **kwargs):
        text = self.dispatch(name, self.args(**kwargs))
        self.assertFalse(text.startswith("tool "), text)
        return json.loads(text)

    def test_real_raw_inputs_produce_reuse_matrix_and_neither_year_is_changed(self):
        import pyreadstat

        before = snapshot(self.country)
        reader = pyreadstat.read_dta
        with mock.patch.object(pyreadstat, "read_dta", wraps=reader) as observed, \
                mock.patch("subprocess.run", side_effect=AssertionError("static assessment must not run code")):
            result = self.call(derived={"lstatus": "activity_status"}, limit=100)
        self.assertEqual(2, observed.call_count)
        self.assertTrue(all(call.kwargs["metadataonly"] for call in observed.call_args_list))
        self.assertEqual(2023, result["sources"]["current"]["year"])
        self.assertEqual(2022, result["sources"]["reference_program"]["year"])
        self.assertEqual(hashlib.sha256(self.program.read_bytes()).hexdigest(), result["sources"]["reference_program"]["sha256"])
        content = result["content"]
        rows = {row["output"]: row for row in content["items"] if row["type"] == "output"}
        self.assertEqual("rename_candidate", rows["educat7"]["status"])
        self.assertEqual("rename_candidate", rows["educat5"]["status"])
        self.assertEqual("derived_candidate", rows["lstatus"]["status"])
        self.assertEqual("input_gap", rows["remittances"]["status"])
        self.assertTrue(content["summary"]["candidate_statuses_are_not_approval"])
        self.assertIn("labor_status", rows["lstatus"]["required_checks"])
        self.assertNotIn("987654321", json.dumps(result))
        self.assertEqual(before, snapshot(self.country))

    def test_reviewed_map_preview_changes_the_input_only_once(self):
        before = snapshot(self.country)
        result = self.call("preview_do_file_renames", mappings={"q_educ": "educ_level"})
        preview = result["content"]
        self.assertFalse(preview["applies_changes"])
        self.assertEqual(1, preview["total_substitutions"])
        self.assertEqual([{"line": 4, "citation": "line 4",
            "before": "replace educat7 = q_educ if age >= 15",
            "after": "replace educat7 = educ_level if age >= 15", "substitutions": 1}], preview["edits"])
        self.assertEqual(before, snapshot(self.country))

    def test_transitive_input_and_condition_evidence_survive_pagination(self):
        offset, seen, counts = 0, [], None
        for _ in range(60):
            result = self.call(offset=offset, limit=2, mappings={"q_educ": "educ_level"})
            content = result["content"]
            counts = counts or content["summary"]
            self.assertEqual(counts, content["summary"])
            self.assertLessEqual(len(json.dumps(result, ensure_ascii=False)), 20_000)
            seen.extend(content["items"])
            if content["next_offset"] is None:
                break
            self.assertGreater(content["next_offset"], offset)
            offset = content["next_offset"]
        else:
            self.fail("assessment pagination did not finish")
        inputs = {row["reference_input"] for row in seen if row["type"] == "dependency" and row["output"] == "educat5"}
        self.assertEqual({"q_educ", "age"}, inputs)
        self.assertEqual(4, counts["recognized_outputs"])

    def test_changed_codes_require_recode_review_even_with_an_explicit_rename(self):
        import pandas as pd
        import pyreadstat

        pyreadstat.write_dta(pd.DataFrame({"educ_level": [1., 3.], "age": [21., 31.]}),
            str(self.current / "Data/Stata/person2023.dta"),
            column_labels={"educ_level": "Highest completed education", "age": "Age"},
            variable_value_labels={"educ_level": {1: "Primary", 3: "Secondary"}})
        result = self.call(mappings={"q_educ": "educ_level"}, query="educat7", limit=100)
        row = next(row for row in result["content"]["items"] if row["type"] == "output")
        self.assertEqual("recode_review", row["status"])
        self.assertIn("category_codes", json.dumps(result))

    def test_a_different_initial_dataset_is_an_explicit_context_gap(self):
        for verb in ("use", "u"):
            with self.subTest(verb=verb):
                code = PROGRAM.replace('"person2022.dta"', '"households.dta"').replace("use ", verb + " ", 1)
                self.program.write_text(code)
                result = self.call(limit=100)
                self.assertFalse(result["content"]["summary"]["analysis_complete"])
                self.assertIn("different dataset", json.dumps(result))
                self.assertTrue(all(row["status"] == "unresolved" for row in result["content"]["items"] if row["type"] == "output"))

    def test_raw_mutation_requires_a_manual_block_edit(self):
        self.program.write_text('replace q_educ = q_educ + 1\ngen educat7 = q_educ\n')
        result = self.call("preview_do_file_renames", mappings={"q_educ": "educ_level"})
        self.assertEqual("error", result["content"]["status"])
        self.assertNotIn("edits", result["content"])

    def test_known_harmonized_outputs_cannot_prove_raw_availability(self):
        import profile_sources

        destination = self.current / "Data/Harmonized/person.dta"
        destination.parent.mkdir()
        destination.write_bytes(b"not read")
        with mock.patch.object(profile_sources, "load_profile") as read:
            result = self.call(current_path="Data/Harmonized/person.dta")
            self.assertEqual("error", result["status"])
            self.assertIn("Harmonized", result["message"])
            read.assert_not_called()

    def test_saved_profiles_need_exact_selection_and_keep_the_snapshot_warning(self):
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "raw_variable_profile"
        sheet.append(["source_dataset", "variable", "variable_label", "storage_type", "value_label_name", "label_source"])
        sheet.append(["person2023.dta", "educ_level", "Highest completed education", "double", "", "raw"])
        sheet.append(["households2023.dta", "hhid", "Household ID", "double", "", "raw"])
        path = self.current / "profile.xlsx"
        book.save(path)
        book.close()
        result = self.call(current_path="profile.xlsx")
        self.assertEqual("dataset_selection_required", result["status"])
        self.assertEqual("current", result["side"])
        self.assertEqual(2, result["available_dataset_count"])
        result = self.call(current_path="profile.xlsx", current_dataset="person2023.dta")
        self.assertEqual("person2023.dta", result["sources"]["current"]["dataset"])
        self.assertEqual("saved_profile_snapshot", result["content"]["availability_basis"])
        self.assertIn("raw_availability", json.dumps(result))

    def test_unknown_and_escaping_paths_fail_before_reading_profiles_or_programs(self):
        import profile_sources

        outside = Path(self.tmp.name) / "outside.do"
        outside.write_text("private")
        (self.reference / "Programs/link.do").symlink_to(outside)
        cases = [{"reference": "GEO_2020_LFS"}, {"do_file": str(outside)},
                 {"do_file": "../../outside.do"}, {"do_file": "Programs/link.do"},
                 {"current_path": str(outside)}, {"reference_path": str(outside)}]
        with mock.patch.object(profile_sources, "load_profile") as read:
            for change in cases:
                for tool in ("assess_do_file_reuse", "preview_do_file_renames"):
                    with self.subTest(tool=tool, change=change):
                        result = self.dispatch(tool, self.args(mappings={"q_educ": "educ_level"}, **change))
                        self.assertIn("failed:", result)
            read.assert_not_called()

    def test_unreadable_or_oversized_programs_do_not_return_partial_inventories(self):
        for contents in (b"\xff\xfe broken", b"x" * (1024 * 1024 + 1)):
            with self.subTest(size=len(contents)):
                self.program.write_bytes(contents)
                result = self.call()
                self.assertEqual("error", result["status"])
                self.assertEqual("reference_program", result["side"])
                self.assertNotIn("summary", result)

    def test_tools_are_exposed_to_all_chat_providers_only_with_a_survey(self):
        names = {"assess_do_file_reuse", "preview_do_file_renames"}
        self.assertTrue(names <= {schema["name"] for schema in self.schemas})
        for name in names:
            self.assertIn(name, chat.SURVEY_ADDENDUM)
            self.assertIn(name, json.dumps(chat.to_openai_tools(self.schemas)))
            self.assertIn(name, json.dumps(chat.to_responses_tools(self.schemas)))
        without, _ = chat.build_tools(None, None)
        self.assertFalse(names & {schema["name"] for schema in without})


if __name__ == "__main__":
    unittest.main()
