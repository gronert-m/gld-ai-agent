"""The reviewed-label export is deterministic, typed, and value-free."""
from __future__ import annotations

import csv
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reviewed_labels as rl


PROFILE = [
    "source_dataset", "variable", "variable_label", "storage_type",
    "label_source", "review_status", "harmonizer_note",
]
VALUES = [
    "source_dataset", "variable", "raw_value", "value_label", "value_kind",
    "label_source", "review_status", "n_obs", "harmonizer_note",
]


def write_book(path: Path, variables=(), categories=()) -> Path:
    variables = list(variables)
    categories = list(categories)
    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append(PROFILE)
    for row in variables:
        profile.append(row)
    values = book.create_sheet("categorical_values")
    values.append(VALUES)
    for row in categories:
        values.append(row)
    marker = book.create_sheet(rl.BUILD_MARKER_SHEET)
    marker.append(["key", "value"])
    marker.append(["schema_version", "1"])
    marker.append(["build_id", "test-build"])
    marker.sheet_state = "veryHidden"
    book.save(path)
    book.close()
    datasets = sorted({str(row[0]) for row in [*variables, *categories]})
    stub = path.name.removesuffix("_harmonizer_workbook.xlsx")
    build_id = "test-build"
    build_root = path.parent / "builds" / build_id
    profile_csv = build_root / "csv" / f"{stub}_variable_profile_combined.csv"
    profile_csv.parent.mkdir(parents=True, exist_ok=True)
    with profile_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["source_dataset", "variable", "variable_label"],
            lineterminator="\n",
        )
        writer.writeheader()
        for row in variables:
            writer.writerow({
                "source_dataset": row[0],
                "variable": row[1],
                "variable_label": (
                    row[2] if len(row) > 4 and str(row[4]).strip() == "raw"
                    else ""
                ),
            })
    categories_csv = (
        build_root / "categorical_csv"
        / f"{stub}_categorical_breakdown_combined.csv"
    )
    categories_csv.parent.mkdir(parents=True, exist_ok=True)
    with categories_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "source_dataset", "variable", "raw_value", "value_label",
            "value_kind",
        ], lineterminator="\n")
        writer.writeheader()
        for row in categories:
            writer.writerow({
                "source_dataset": row[0],
                "variable": row[1],
                "raw_value": row[2],
                "value_label": (
                    row[3] if len(row) > 5 and str(row[5]).strip() == "raw"
                    else ""
                ),
                "value_kind": row[4],
            })
    candidate_csv = (
        build_root / "candidate_csv" / f"{stub}_gld_candidate_mapping.csv"
    )
    candidate_xlsx = (
        build_root / "candidate_xlsx" / f"{stub}_gld_candidate_mapping.xlsx"
    )
    for candidate in (candidate_csv, candidate_xlsx):
        candidate.parent.mkdir(parents=True, exist_ok=True)
        candidate.write_bytes(b"fixture")
    project = path.parent.parent
    artifact_paths = (path, profile_csv, categories_csv, candidate_csv,
                      candidate_xlsx)
    artifacts = {
        item.relative_to(project).as_posix(): hashlib.sha256(
            item.read_bytes()
        ).hexdigest()
        for item in artifact_paths
    }
    receipt = {
        "schema_version": 2,
        "state": "complete",
        "build_id": build_id,
        "workbook": path.name,
        "workbook_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "inputs": [{
            "name": name,
            "sha256": hashlib.sha256(name.encode()).hexdigest(),
        } for name in datasets],
        "artifacts": artifacts,
        "name_mapping_sha256": {name: None for name in datasets},
    }
    path.with_name(f"{stub}_build.json").write_text(
        json.dumps(receipt), encoding="utf-8"
    )
    return path


class ReviewedLabelsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.survey = Path(temporary.name) / "GEO_2024_LFS"
        self.survey.mkdir()
        self.workbook = (
            self.survey / "Work" / "harmonization-prep" / "varprofile"
            / "output" / "geo_2024_lfs_raw_harmonizer_workbook.xlsx"
        )

    def test_missing_artifact_has_the_fixed_path_and_no_revision(self):
        document = rl.build_artifact(self.survey)
        self.assertEqual({
            "schema_version": "1.2",
            "status": "missing",
            "survey_id": "GEO_2024_LFS",
            "input_revision": None,
            "variables": [],
        }, document)
        path = rl.write_artifact(self.survey)
        self.assertEqual(
            self.survey / "Work" / "harmonization-prep" / "labels"
            / "reviewed-labels.json",
            path,
        )
        self.assertEqual(document, rl.load_artifact(path))

    def test_exports_all_accepted_provenance_and_exact_typed_codes(self):
        secret = "DO NOT PUBLISH THIS REVIEW NOTE"
        write_book(self.workbook, [
            ["z_person.dta", "z_raw", "Raw label", "byte", "raw", "", secret],
            ["person.dta", "manual", "Manual label", "byte", "missing", "", secret],
            ["person.dta", "exact", "Exact label", "byte", "recovered (exact)", "", secret],
            ["person.dta", "sure", "Sure label", "byte", "proposed (sure)", "", secret],
            ["person.dta", "unsure", "Unsure label", "byte", "proposed (unsure)", "", secret],
            ["person.dta", "reviewed", "Reviewed label", "byte", "reviewed", "", secret],
            ["person.dta", "unknown", "Ambiguous old label", "byte", "unknown", "", secret],
            ["person.dta", "blank_source", "Ambiguous blank source", "byte", "", "", secret],
            ["person.dta", "approved_unknown", "Unrelated approval", "byte", "unknown", "approved", secret],
            ["person.dta", "rejected", "Bad label", "byte", "proposed (sure)", "rejected", secret],
            ["person.dta", "blank", None, "byte", "missing", "", secret],
            ["person.dta", "codes_only", None, "str2", "missing", "", secret],
        ], [
            ["person.dta", "codes_only", "01", "North", "string", "raw", "", 3, secret],
            ["person.dta", "codes_only", "1", "One", "string", "reviewed", "", 2, secret],
            ["person.dta", "sure", 1, "Yes", "numeric", "proposed (sure)", "", 5, secret],
            ["person.dta", "sure", 2, "Wrong", "numeric",
             "proposed (sure)", "rejected", 1, secret],
        ])

        document = rl.build_artifact(self.survey)
        self.assertEqual("ready", document["status"])
        self.assertEqual(
            ["approved_unknown", "codes_only", "exact", "manual", "rejected",
             "reviewed", "sure", "unsure", "z_raw"],
            [item["source_variable"] for item in document["variables"]],
        )
        by_variable = {item["source_variable"]: item for item in document["variables"]}
        self.assertEqual("source_data", by_variable["z_raw"]["variable_label"]["provenance"])
        self.assertEqual("human_reviewed", by_variable["manual"]["variable_label"]["provenance"])
        self.assertEqual("exact_recovery", by_variable["exact"]["variable_label"]["provenance"])
        self.assertEqual("human_reviewed", by_variable["reviewed"]["variable_label"]["provenance"])
        self.assertNotIn("unknown", by_variable)
        self.assertNotIn("blank_source", by_variable)
        self.assertEqual(
            "human_reviewed",
            by_variable["approved_unknown"]["variable_label"]["provenance"],
        )
        self.assertEqual(
            "model_proposal_sure",
            by_variable["sure"]["variable_label"]["provenance"],
        )
        self.assertEqual(
            "model_proposal_unsure",
            by_variable["unsure"]["variable_label"]["provenance"],
        )
        self.assertTrue(by_variable["rejected"]["variable_label_rejected"])
        self.assertNotIn("variable_label", by_variable["rejected"])
        self.assertEqual(
            ["string:01", "string:1"],
            [item["code_identity"] for item in by_variable["codes_only"]["value_labels"]],
        )
        self.assertEqual("numeric:1e0", by_variable["sure"]["value_labels"][0]["code_identity"])
        self.assertEqual("1", by_variable["sure"]["value_labels"][0]["raw_value_text"])
        self.assertEqual(
            [{"value_kind": "numeric", "raw_value_text": "2",
              "code_identity": "numeric:2e0"}],
            by_variable["sure"]["rejected_value_labels"],
        )
        rendered = json.dumps(document)
        self.assertNotIn(secret, rendered)
        self.assertNotIn(str(self.workbook), rendered)
        self.assertNotIn("Bad label", rendered)
        self.assertNotIn("Wrong", rendered)
        self.assertNotIn('"blank"', rendered)

    def test_mapping_review_cannot_approve_or_reject_labels(self):
        write_book(self.workbook, [
            ["person.dta", "approved_unknown", "Ambiguous", "byte",
             "unknown", "approved", "note"],
            ["person.dta", "rejected_raw", "Raw survey label", "byte",
             "raw", "rejected", "note"],
        ])
        book = openpyxl.load_workbook(self.workbook)
        book["raw_variable_profile"].cell(1, 6).value = \
            "harmonizer_review_status"
        book.save(self.workbook)
        book.close()

        by_variable = {
            item["source_variable"]: item
            for item in rl.build_artifact(self.survey)["variables"]
        }
        self.assertNotIn("approved_unknown", by_variable)
        self.assertEqual(
            "source_data",
            by_variable["rejected_raw"]["variable_label"]["provenance"],
        )

    def test_edited_variable_cell_cannot_keep_raw_provenance(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        book = openpyxl.load_workbook(self.workbook)
        book["raw_variable_profile"].cell(2, 3).value = \
            "Age at last birthday"
        book.save(self.workbook)
        book.close()

        variable = rl.build_artifact(self.survey)["variables"][0]
        self.assertEqual("Age at last birthday",
                         variable["variable_label"]["text"])
        self.assertEqual("human_reviewed",
                         variable["variable_label"]["provenance"])

    def test_edited_category_cell_cannot_keep_raw_provenance(self):
        write_book(self.workbook, [
            ["person.dta", "status", "Work status", "byte", "raw", "", "note"],
        ], [
            ["person.dta", "status", 1, "Yes", "numeric", "raw", "", 4, "note"],
        ])
        book = openpyxl.load_workbook(self.workbook)
        book["categorical_values"].cell(2, 4).value = "Worked"
        book.save(self.workbook)
        book.close()

        category = rl.build_artifact(self.survey)["variables"][0][
            "value_labels"
        ][0]
        self.assertEqual("Worked", category["text"])
        self.assertEqual("human_reviewed", category["provenance"])

    def test_explicit_label_approval_and_rejection_control_export(self):
        write_book(self.workbook, [
            ["person.dta", "approved", "Checked label", "byte",
             "proposed (unsure)", "approved", "note"],
            ["person.dta", "rejected", "Bad label", "byte", "raw",
             "rejected", "note"],
        ])

        by_variable = {
            item["source_variable"]: item
            for item in rl.build_artifact(self.survey)["variables"]
        }
        self.assertEqual(
            "human_reviewed",
            by_variable["approved"]["variable_label"]["provenance"],
        )
        self.assertTrue(by_variable["rejected"]["variable_label_rejected"])
        self.assertNotIn("variable_label", by_variable["rejected"])

    def test_rejected_source_markers_publish_variable_and_code_tombstones(self):
        write_book(self.workbook, [
            ["person.dta", "status", "Wrong status meaning", "byte",
             "rejected", "", "note"],
        ], [
            ["person.dta", "status", 1, "Wrong answer meaning", "numeric",
             "rejected", "", 4, "note"],
        ])

        variable = rl.build_artifact(self.survey)["variables"][0]
        self.assertTrue(variable["variable_label_rejected"])
        self.assertNotIn("variable_label", variable)
        self.assertEqual([], variable["value_labels"])
        self.assertEqual([{
            "value_kind": "numeric",
            "raw_value_text": "1",
            "code_identity": "numeric:1e0",
        }], variable["rejected_value_labels"])
        rendered = json.dumps(variable)
        self.assertNotIn("Wrong status meaning", rendered)
        self.assertNotIn("Wrong answer meaning", rendered)

    def test_public_code_identity_uses_the_shared_lossless_rule(self):
        self.assertEqual("numeric:1e0", rl.code_identity(1, "numeric"))
        self.assertEqual("numeric:1e0", rl.code_identity("1.0", "numeric"))
        self.assertEqual("string:01", rl.code_identity("01", "string"))
        self.assertNotEqual(
            rl.code_identity("01", "string"), rl.code_identity("1", "string")
        )

    def test_name_and_numeric_code_placeholders_remain_missing(self):
        write_book(self.workbook, [
            ["person.dta", "age", "AGE", "byte", "raw", "", "note"],
            ["person.dta", "status", "Labor status", "byte", "raw", "", "note"],
        ], [
            ["person.dta", "status", 1, "1.0", "numeric", "raw", "", 5, "note"],
            ["person.dta", "status", 2, "Employed", "numeric", "raw", "", 7, "note"],
        ])

        document = rl.build_artifact(self.survey)
        by_variable = {item["source_variable"]: item
                       for item in document["variables"]}
        self.assertNotIn("age", by_variable)
        self.assertEqual(
            ["Employed"],
            [item["text"] for item in by_variable["status"]["value_labels"]],
        )

    def test_validator_rejects_placeholder_labels(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        document = rl.build_artifact(self.survey)

        variable_placeholder = deepcopy(document)
        variable_placeholder["variables"][0]["variable_label"]["text"] = "AGE"
        with self.assertRaisesRegex(rl.ReviewedLabelsError,
                                    "variable-name placeholder"):
            rl.validate_artifact(variable_placeholder)

        category_placeholder = deepcopy(document)
        category_placeholder["variables"][0]["value_labels"] = [{
            "value_kind": "numeric",
            "raw_value_text": "1",
            "code_identity": "numeric:1e0",
            "text": "1.0",
            "provenance": "source_data",
        }]
        with self.assertRaisesRegex(rl.ReviewedLabelsError,
                                    "category-code placeholder"):
            rl.validate_artifact(category_placeholder)

    def test_output_is_deterministic_and_write_is_atomic(self):
        write_book(self.workbook, [
            ["b.dta", "z", "Zone code", "byte", "raw", "", "note"],
            ["a.dta", "a", "Age in years", "byte", "raw", "", "note"],
        ])
        path = rl.write_artifact(self.survey)
        first = path.read_bytes()
        self.assertEqual(["a.dta", "b.dta"], [
            item["source_dataset"] for item in rl.load_artifact(path)["variables"]
        ])
        rl.write_artifact(self.survey)
        self.assertEqual(first, path.read_bytes())

        with mock.patch.object(rl.json, "dump", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                rl.write_artifact(self.survey)
        self.assertEqual(first, path.read_bytes())
        self.assertEqual([], list(path.parent.glob(f".{path.name}.*.tmp")))

    def test_absolute_dataset_identity_is_rejected_without_publication(self):
        write_book(self.workbook, [
            ["/Users/person.dta", "age", "Age", "byte", "raw", "", "note"],
        ])
        with self.assertRaisesRegex(rl.ReviewedLabelsError, "safe relative"):
            rl.write_artifact(self.survey)
        self.assertFalse(rl.artifact_path(self.survey).exists())

    def test_symlinked_labels_folder_cannot_redirect_publication(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        outside = self.survey.parent / "outside-labels"
        outside.mkdir()
        labels = rl.artifact_path(self.survey).parent
        labels.parent.mkdir(parents=True, exist_ok=True)
        try:
            labels.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        with self.assertRaisesRegex(rl.ReviewedLabelsError,
                                    "symlink or junction"):
            rl.write_artifact(self.survey)
        self.assertFalse((outside / rl.ARTIFACT_NAME).exists())

    def test_owned_short_alias_is_used_for_read_and_write(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        durable = self.survey / "Work" / "harmonization-prep"
        active = self.survey.parent / "short-prep"
        try:
            active.symlink_to(durable, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        active_workbook = active / self.workbook.relative_to(durable)
        written = rl.write_artifact(
            self.survey,
            workbook_path=active_workbook,
            output_roots=(durable, active),
        )
        self.assertEqual(active / "labels" / rl.ARTIFACT_NAME, written)
        self.assertTrue((durable / "labels" / rl.ARTIFACT_NAME).is_file())

    def test_short_alias_to_another_directory_is_rejected(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        durable = self.survey / "Work" / "harmonization-prep"
        outside = self.survey.parent / "unrelated-short-target"
        outside.mkdir()
        active = self.survey.parent / "short-prep"
        try:
            active.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")

        with self.assertRaisesRegex(
                rl.ReviewedLabelsError, "does not identify its durable root"):
            rl.write_artifact(
                self.survey, output_roots=(durable, active)
            )
        self.assertFalse((outside / "labels" / rl.ARTIFACT_NAME).exists())

    def test_workbook_override_outside_survey_is_rejected(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        outside = self.survey.parent / "other_harmonizer_workbook.xlsx"
        outside.write_bytes(self.workbook.read_bytes())
        with self.assertRaisesRegex(rl.ReviewedLabelsError,
                                    "outside the survey folder"):
            rl.write_artifact(self.survey, workbook_path=outside)

    def test_receipt_build_id_must_match_the_embedded_workbook_marker(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        receipt_path = self.workbook.with_name("geo_2024_lfs_raw_build.json")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["build_id"] = "newer-build"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

        with self.assertRaisesRegex(
                rl.ReviewedLabelsError, "build identities do not match"):
            rl.build_artifact(self.survey)

    def test_receipt_requires_one_name_mapping_revision_per_input(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        receipt_path = self.workbook.with_name("geo_2024_lfs_raw_build.json")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["name_mapping_sha256"] = {}
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

        with self.assertRaisesRegex(rl.ReviewedLabelsError,
                                    "profile receipt is malformed"):
            rl.build_artifact(self.survey)

    def test_validator_rejects_duplicate_inputs_and_unrelated_receipt(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        document = rl.build_artifact(self.survey)
        self.assertEqual(
            {"person.dta": None},
            document["input_revision"]["profile_build"]["name_mapping_sha256"],
        )

        duplicate = deepcopy(document)
        duplicate["input_revision"]["profile_build"]["inputs"].append({
            "name": "person.dta",
            "sha256": "0" * 64,
        })
        with self.assertRaisesRegex(
                rl.ReviewedLabelsError, "profile input identities"):
            rl.validate_artifact(duplicate)

        unrelated = deepcopy(document)
        unrelated["input_revision"]["profile_build"]["ref"] = \
            "Work/harmonization-prep/varprofile/output/unrelated_build.json"
        with self.assertRaisesRegex(
                rl.ReviewedLabelsError, "profile receipt identity"):
            rl.validate_artifact(unrelated)

    def test_strict_schema_rejects_extra_fields_and_mistyped_identity(self):
        write_book(self.workbook, [
            ["person.dta", "age", "Age in years", "byte", "raw", "", "note"],
        ])
        document = rl.build_artifact(self.survey)
        extra = deepcopy(document)
        extra["review_note"] = "must never be accepted"
        with self.assertRaisesRegex(rl.ReviewedLabelsError, "schema validation"):
            rl.validate_artifact(extra)

        invalid = deepcopy(document)
        invalid["variables"][0]["value_labels"] = [{
            "value_kind": "string",
            "raw_value_text": "01",
            "code_identity": "numeric:1e0",
            "text": "North",
            "provenance": "source_data",
        }]
        with self.assertRaisesRegex(rl.ReviewedLabelsError, "schema validation"):
            rl.validate_artifact(invalid)

        inconsistent = deepcopy(document)
        inconsistent["variables"][0]["value_labels"] = [{
            "value_kind": "numeric",
            "raw_value_text": "2",
            "code_identity": "numeric:1e0",
            "text": "Two",
            "provenance": "source_data",
        }]
        with self.assertRaisesRegex(rl.ReviewedLabelsError, "inconsistent typed"):
            rl.validate_artifact(inconsistent)

    def test_rejected_blank_cells_publish_text_free_tombstones(self):
        write_book(
            self.workbook,
            [["person.dta", "sex", None, "byte", "missing", "rejected", ""]],
            [["person.dta", "sex", 9, None, "numeric", "missing",
              "rejected", 3, ""]],
        )
        document = rl.build_artifact(self.survey)
        self.assertEqual(1, len(document["variables"]))
        variable = document["variables"][0]
        self.assertTrue(variable["variable_label_rejected"])
        self.assertNotIn("variable_label", variable)
        self.assertEqual([{
            "value_kind": "numeric",
            "raw_value_text": "9",
            "code_identity": rl.code_identity("9", "numeric"),
        }], variable["rejected_value_labels"])


if __name__ == "__main__":
    unittest.main()
