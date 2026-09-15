"""Compare both survey years through the actual chat dispatch, without a model."""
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


def snapshot(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


def workbook(path, datasets):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "raw_variable_profile"
    sheet.append(["source_dataset", "variable", "variable_label", "storage_type",
                  "value_label_name", "total_obs", "nonmissing", "missing", "label_source"])
    cats = book.create_sheet("categorical_values")
    cats.append(["source_dataset", "variable", "raw_value", "value_label", "n_obs", "label_source"])
    for dataset in datasets:
        sheet.append([dataset, "educ", "Highest education", "byte", "education", 10, 9, 1, "raw"])
        cats.append([dataset, "educ", 1, "Primary", 9, "raw"])
    book.save(path)
    book.close()


class TestProfileComparisonChat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.country = Path(self.tmp.name) / "GEO"
        self.current = self.country / "GEO_2023_LFS"
        self.previous = self.country / "GEO_2022_LFS"
        for folder in (self.current, self.previous):
            (folder / "Data/Stata").mkdir(parents=True)
            (folder / "Work").mkdir()
        self.schemas, self.dispatch = chat.build_tools(None, None, survey_root=self.current)
        found = json.loads(self.dispatch("find_related_surveys", {}))
        self.reference = found["surveys"][0]["reference"]

    def compare(self, **kwargs):
        args = {"current_path": "Data/Stata/person.dta", "reference": self.reference,
                "reference_path": "Data/Stata/person.dta", **kwargs}
        result = self.dispatch("compare_variable_profiles", args)
        self.assertFalse(result.startswith("compare_variable_profiles failed:"), result)
        return json.loads(result)

    def write_datasets(self):
        import pandas as pd
        import pyreadstat

        for folder, extra, label, category in (
                (self.current, "new_question", "Highest completed level", "Primary completed"),
                (self.previous, "old_question", "Education", "Primary")):
            pyreadstat.write_dta(
                pd.DataFrame({"educ": [1., 2.], "unchanged": [987654321., 123456789.], extra: [1., 0.]}),
                str(folder / "Data/Stata/person.dta"), column_labels={"educ": label},
                variable_value_labels={"educ": {1: category, 2: "Secondary"}})

    def test_real_dataset_comparison_reads_only_metadata_and_changes_no_files(self):
        import pyreadstat

        self.write_datasets()
        before = snapshot(self.country)
        reader = pyreadstat.read_dta
        with mock.patch.object(pyreadstat, "read_dta", wraps=reader) as observed, \
                mock.patch("subprocess.run", side_effect=AssertionError("comparison must not execute code")):
            result = self.compare(status="all")
        self.assertEqual(2, observed.call_count)
        self.assertTrue(all(call.kwargs.get("metadataonly") is True for call in observed.call_args_list))
        self.assertTrue(result["read_only"])
        self.assertEqual(2023, result["sources"]["current"]["year"])
        self.assertEqual(2022, result["sources"]["reference"]["year"])
        serialized = json.dumps(result)
        for word in ("new_question", "old_question", "Primary completed", "Primary", "Highest completed level"):
            self.assertIn(word, serialized)
        self.assertNotIn("987654321", serialized)
        self.assertEqual(before, snapshot(self.country))

    def test_a_workbook_with_multiple_datasets_requires_explicit_selection(self):
        workbook(self.current / "Work/profile.xlsx", ["person2023.dta", "household2023.dta"])
        workbook(self.previous / "Work/profile.xlsx", ["person2022.dta"])
        args = {"current_path": "Work/profile.xlsx", "reference_path": "Work/profile.xlsx"}
        result = self.compare(**args)
        self.assertEqual("dataset_selection_required", result["status"])
        self.assertEqual("current", result["side"])
        self.assertEqual({"person2023.dta", "household2023.dta"}, set(result["available_datasets"]))
        result = self.compare(**args, current_dataset="person2023.dta")
        self.assertEqual("person2023.dta", result["sources"]["current"]["dataset"])
        self.assertEqual("person2022.dta", result["sources"]["reference"]["dataset"])
        self.assertIn("raw_variable_profile", json.dumps(result))

    def test_reference_selection_is_reported_on_the_correct_side(self):
        workbook(self.current / "Work/profile.xlsx", ["person2023.dta"])
        workbook(self.previous / "Work/profile.xlsx", ["person2022.dta", "household2022.dta"])
        result = self.compare(current_path="Work/profile.xlsx", reference_path="Work/profile.xlsx")
        self.assertEqual("dataset_selection_required", result["status"])
        self.assertEqual("reference", result["side"])

    def test_path_escapes_and_unknown_references_fail_before_either_file_is_read(self):
        import profile_sources

        outside = Path(self.tmp.name) / "outside.dta"
        outside.write_bytes(b"private")
        (self.current / "Data/Stata/link.dta").symlink_to(outside)
        (self.previous / "Data/Stata/link.dta").symlink_to(outside)
        cases = [{"current_path": str(outside)}, {"current_path": "Data/Stata/link.dta"},
                 {"reference_path": "../../outside.dta"},
                 {"reference_path": str(outside)}, {"reference_path": "Data/Stata/link.dta"},
                 {"reference": "GEO_2021_LFS"}]
        with mock.patch.object(profile_sources, "load_profile") as read:
            for change in cases:
                args = {"current_path": "Data/Stata/person.dta", "reference": self.reference,
                        "reference_path": "Data/Stata/person.dta", **change}
                with self.subTest(change=change):
                    self.assertIn("failed:", self.dispatch("compare_variable_profiles", args))
            read.assert_not_called()

    def test_schema_dispatch_and_provider_adapters_expose_the_comparison(self):
        schema = next(tool for tool in self.schemas if tool["name"] == "compare_variable_profiles")
        self.assertEqual({"current_path", "reference", "reference_path"}, set(schema["input_schema"]["required"]))
        self.assertIn("compare_variable_profiles", chat.SURVEY_ADDENDUM)
        self.assertIn("compare_variable_profiles", json.dumps(chat.to_openai_tools(self.schemas)))
        self.assertIn("compare_variable_profiles", json.dumps(chat.to_responses_tools(self.schemas)))
        without_survey, _ = chat.build_tools(None, None)
        self.assertNotIn("compare_variable_profiles", {tool["name"] for tool in without_survey})

    def test_an_unreadable_profile_returns_a_bounded_failure_without_comparison_counts(self):
        import profile_sources

        self.write_datasets()
        with mock.patch.object(profile_sources, "load_profile", side_effect=ValueError("bad field " * 10_000)):
            result = self.compare()
        self.assertEqual("error", result["status"])
        self.assertEqual("current", result["side"])
        self.assertNotIn("summary", result)
        self.assertLess(len(json.dumps(result)), 2000)

    def test_declared_labels_and_observed_categories_are_not_treated_as_equivalent(self):
        self.write_datasets()
        workbook(self.previous / "Work/profile.xlsx", ["person2022.dta"])
        result = self.compare(reference_path="Work/profile.xlsx")
        text = json.dumps(result["content"]).lower()
        self.assertIn("unavailable", text)
        self.assertIn("defined_labels", text)
        self.assertIn("observed_codes", text)

    def test_category_changes_beyond_the_metadata_excerpt_limit_are_found(self):
        import pandas as pd
        import pyreadstat

        for folder, prefix in ((self.current, "Current"), (self.previous, "Previous")):
            pyreadstat.write_dta(pd.DataFrame({"educ": [0.]}),
                                str(folder / "Data/Stata/person.dta"),
                                variable_value_labels={"educ": {
                                    code: f"{prefix} level {code}" for code in range(65)}})
        offset = 0
        evidence = []
        for _ in range(30):
            result = self.compare(offset=offset, limit=7)
            self.assertLessEqual(len(json.dumps(result, ensure_ascii=False)), 20_000)
            content = result["content"]
            evidence.extend(content["items"])
            if content["next_offset"] is None:
                break
            self.assertGreater(content["next_offset"], offset)
            offset = content["next_offset"]
        else:
            self.fail("comparison pagination did not finish")
        self.assertIn("Current level 64", json.dumps(evidence))
        self.assertIn("Previous level 64", json.dumps(evidence))


if __name__ == "__main__":
    unittest.main()
