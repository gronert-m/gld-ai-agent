"""Trusted payload construction from a synthetic approved assembly."""
from __future__ import annotations

import csv
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import openpyxl
import pandas as pd
import pyreadstat
from pypdf import PdfWriter

HARMONIZATION = Path(__file__).resolve().parents[1]
READINESS_TESTS = HARMONIZATION.parent / "readiness" / "tests"
for folder in (HARMONIZATION, READINESS_TESTS):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import payload_builder as builder
import harmonize
import plan_choices
import proposal_transport
import protocol_fakes
import reviewed_labels
import schema_catalog
import section_session
import workbook_labels


SURVEY_ID = "TST_2024_LFS"
MASTER = "TST_2024_LFS_V01_M"
HARMONIZED = "TST_2024_LFS_V01_M_V01_A_GLD"
PRIVATE_DRAFT_VALUE = "PRIVATE_MODEL_DRAFT_83017"


def _write_pdf(path: Path, pages: int = 2, *, title: str | None = None) -> None:
    """A blank PDF. CHANGED (2026-10-01, B4a item 6): the optional
    ``title`` writes a /Title, so two blank PDFs can have other bytes.
    Without it the bytes stay as they were."""
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    if title is not None:
        writer.add_metadata({"/Title": title})
    with path.open("wb") as handle:
        writer.write(handle)


def _write_dta(path: Path, frame: pd.DataFrame, *, labels=None,
               value_labels=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(
        frame,
        str(path),
        column_labels=labels or {},
        variable_value_labels=value_labels or {},
    )


class PayloadBuilderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.survey = self.root / SURVEY_ID
        self.master = self.survey / MASTER
        self.work = self.survey / HARMONIZED / "Work"
        self.prep = self.work / "harmonization-prep"
        self.stata = self.master / "Data" / "Stata"
        self.dataset = self.prep / "assembly" / "assembled.dta"

    def frame(self, *, duplicate_key: bool = False) -> pd.DataFrame:
        pid = [1, 2, 1, 2]
        if duplicate_key:
            pid[-1] = 1
        return pd.DataFrame({
            "hhid": [1, 1, 2, 2],
            "pid": pid,
            "respondent_name": ["Alice", "Bob", "Alice", "Bob"],
            "digit_code": ["01", "02", "01", "02"],
            "q_work": [1, 2, 1, 2],
            "age": [20, 35, 48, 62],
            "weight": [1.25, 1.50, 0.75, 2.0],
        })

    def plant(self, *, duplicate_key: bool = False,
              plan_status: str = "assembled", extra_columns=None,
              extra_labels=None, extra_value_labels=None, row_key=None) -> None:
        """Plant the invented survey.

        CHANGED (2026-10-01, B3, R4): the optional ``row_key`` sets the
        master key, the append key and the key of the master dataset in the
        plan, before its fingerprint. The default keeps the fixture as it
        was (hhid, pid). This extends the fixture; no assertion changes."""
        import assembly

        frame = self.frame(duplicate_key=duplicate_key)
        for name, values in (extra_columns or {}).items():
            frame[name] = values
        labels = {
            "hhid": "Household identifier",
            "pid": "Person line number",
            "respondent_name": "Respondent name",
            "digit_code": "Two-character response code",
            "q_work": "Worked for pay or profit last week",
            "age": "Age in completed years",
            "weight": "Person weight",
        }
        value_labels = {"q_work": {1: "Yes", 2: "No"}}
        # CHANGED (2026-09-30, GEO section run): the section run test needs
        # labeled invented Region and Urban_Rural columns in this fixture.
        labels.update(extra_labels or {})
        value_labels.update(extra_value_labels or {})
        _write_dta(self.dataset, frame, labels=labels, value_labels=value_labels)
        _write_dta(self.stata / "persons.dta", frame, labels=labels,
                   value_labels=value_labels)
        _write_dta(
            self.stata / "industry_codes.dta",
            pd.DataFrame({"industry_code": [1, 2], "industry_name": ["A", "B"]}),
        )
        self.prep.mkdir(parents=True, exist_ok=True)
        (self.prep / "dataset-classification.json").write_text(
            json.dumps({"rows": [
                {"dataset": "persons.dta", "classification": "labor"},
                {"dataset": "industry_codes.dta", "classification": "industry_lookup"},
            ]}),
            encoding="utf-8",
        )
        plan = {
            "survey": SURVEY_ID,
            "status": plan_status,
            "master": "persons.dta",
            "master_key": list(row_key or ["hhid", "pid"]),
            "append_key": list(row_key or ["hhid", "pid"]),
            "master_level": "person",
            "steps": [{
                "n": 1,
                "operation": "merge",
                "input": "industry_codes.dta",
                "key": ["industry_code"],
                "expected": "m:1",
                "level": "industry",
            }],
            "left_out": [],
            "no_join": [],
            "incomplete": False,
            "keys": [{
                "dataset": "persons.dta",
                "key": list(row_key or ["hhid", "pid"]),
                "level": "person",
                "grain": "person",
            }],
            "shared_period_column": "",
            "period_order_read": [],
            "not_relevant": [],
            "duplicate_rules": [],
        }
        fingerprint = assembly.plan_fingerprint(plan)
        plan["saved"] = str(self.dataset)
        plan["stata"] = {
            "status": "saved",
            "final_run": {
                "ok": True,
                "saves": True,
                "saved": str(self.dataset),
                "plan_fingerprint": fingerprint,
                "final": {"rows": len(frame), "columns": len(frame.columns)},
            },
        }
        (self.prep / "assembly-plan.json").write_text(
            json.dumps(plan, indent=2) + "\n", encoding="utf-8"
        )
        _write_pdf(self.master / "Doc" / "Questionnaires" / "Labor Form.pdf")
        # CHANGED (2026-10-01, B4a items 6 and 7): before, the comment said
        # that a tempting filename was not enough to become a crosswalk
        # candidate. After item 7 no payload holds a candidate. The two blank
        # PDFs were byte copies (the same sha256), and item 6 attaches a copy
        # once, so this PDF gets a title and other bytes. The tests mean two
        # questionnaires. Owner, 2026-10-01: "PLease ensure no duplicate
        # questionnaire to avoid token waste".
        _write_pdf(self.master / "Doc" / "Questionnaires" / "ISIC Questionnaire.pdf",
                   title="ISIC")
        plan_choices.save_dataset(self.survey, self.dataset)

    def build(self, **kwargs) -> builder.PayloadBuild:
        return builder.build_and_persist_lstatus_payload(
            self.survey,
            approved_dependencies=kwargs.get("approved_dependencies"),
        )

    def write_reviewed_workbook(self, *, variable_label="Worked last week",
                                value_one="Yes", value_two="No",
                                note="SECRET REVIEW NOTE") -> Path:
        path = workbook_labels.prep_workbook_path(self.survey)
        assert path is not None
        path.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.Workbook()
        profile = book.active
        profile.title = workbook_labels.PROFILE_SHEET
        profile.append([
            "source_dataset", "variable", "variable_label", "storage_type",
            "label_source", "review_status", "harmonizer_note",
        ])
        for name in self.frame().columns:
            label = variable_label if name == "q_work" else None
            source = "reviewed" if name == "q_work" else "missing"
            profile.append([
                "persons.dta", name, label,
                "str20" if name in {"respondent_name", "digit_code"} else "double",
                source, "", note,
            ])
        # The review snapshot inventories every dataset used by the approved
        # assembly, even when a lookup contributes no reviewed label.
        profile.append([
            "industry_codes.dta", "industry_code", None, "double",
            "missing", "", note,
        ])
        profile.append([
            "industry_codes.dta", "industry_name", None, "str1",
            "missing", "", note,
        ])
        values = book.create_sheet(workbook_labels.VALUES_SHEET)
        values.append([
            "source_dataset", "variable", "raw_value", "value_label",
            "value_kind", "label_source", "review_status", "n_obs",
        ])
        values.append(["persons.dta", "q_work", 1, value_one, "numeric",
                       "reviewed", "", 2])
        values.append(["persons.dta", "q_work", 2, value_two, "numeric",
                       "reviewed", "", 2])
        book.save(path)
        book.close()
        self.write_profile_receipt(path)
        return path

    def write_profile_receipt(self, path: Path) -> Path:
        stub = path.name.removesuffix("_harmonizer_workbook.xlsx")
        build_id = "payload-test-build"
        book = openpyxl.load_workbook(path)
        if reviewed_labels.BUILD_MARKER_SHEET in book.sheetnames:
            del book[reviewed_labels.BUILD_MARKER_SHEET]
        marker = book.create_sheet(reviewed_labels.BUILD_MARKER_SHEET)
        marker.append(["key", "value"])
        marker.append(["schema_version", 1])
        marker.append(["build_id", build_id])
        marker.sheet_state = "veryHidden"
        book.save(path)
        book.close()
        names = ("persons.dta", "industry_codes.dta")
        build_root = path.parent / "builds" / build_id
        profile_csv = (
            build_root / "csv" / f"{stub}_variable_profile_combined.csv"
        )
        profile_csv.parent.mkdir(parents=True, exist_ok=True)
        category_csv = (
            build_root / "categorical_csv"
            / f"{stub}_categorical_breakdown_combined.csv"
        )
        category_csv.parent.mkdir(parents=True, exist_ok=True)
        with profile_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=[
                "source_dataset", "variable", "variable_label",
            ], lineterminator="\n")
            writer.writeheader()
            for name in names:
                _, metadata = pyreadstat.read_dta(
                    str(self.stata / name), metadataonly=True
                )
                labels = metadata.column_names_to_labels or {}
                for variable in metadata.column_names:
                    writer.writerow({
                        "source_dataset": name,
                        "variable": variable,
                        "variable_label": labels.get(variable) or "",
                    })
        with category_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=[
                "source_dataset", "variable", "raw_value", "value_label",
                "value_kind",
            ], lineterminator="\n")
            writer.writeheader()
            for name in names:
                _, metadata = pyreadstat.read_dta(
                    str(self.stata / name), metadataonly=True
                )
                for variable, labels in (
                        metadata.variable_value_labels or {}).items():
                    for raw_value, label in labels.items():
                        writer.writerow({
                            "source_dataset": name,
                            "variable": variable,
                            "raw_value": raw_value,
                            "value_label": label or "",
                            "value_kind": (
                                "string" if isinstance(raw_value, str)
                                else "numeric"
                            ),
                        })
        candidate_csv = (
            build_root / "candidate_csv"
            / f"{stub}_gld_candidate_mapping.csv"
        )
        candidate_xlsx = (
            build_root / "candidate_xlsx"
            / f"{stub}_gld_candidate_mapping.xlsx"
        )
        for candidate in (candidate_csv, candidate_xlsx):
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_bytes(b"fixture")
        project_root = path.parent.parent
        artifact_paths = (
            path, profile_csv, category_csv, candidate_csv, candidate_xlsx,
        )
        artifacts = {
            item.relative_to(project_root).as_posix(): hashlib.sha256(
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
                "sha256": hashlib.sha256((self.stata / name).read_bytes()).hexdigest(),
            } for name in names],
            "artifacts": artifacts,
            "name_mapping_sha256": {
                name: (
                    hashlib.sha256(
                        Path(f"{self.stata / name}.names.json").read_bytes()
                    ).hexdigest()
                    if Path(f"{self.stata / name}.names.json").is_file()
                    else None
                )
                for name in names
            },
        }
        path.with_name(f"{stub}_build.json").write_text(
            json.dumps(receipt), encoding="utf-8"
        )
        return path.with_name(f"{stub}_build.json")

    def strip_assembled_work_labels(self) -> None:
        frame = self.frame()
        labels = {
            "hhid": "Household identifier",
            "pid": "Person line number",
            "respondent_name": "Respondent name",
            "digit_code": "Two-character response code",
            "q_work": "",
            "age": "Age in completed years",
            "weight": "Person weight",
        }
        _write_dta(self.dataset, frame, labels=labels, value_labels={})
        plan_choices.save_dataset(self.survey, self.dataset)

    @staticmethod
    def read(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    def assert_assembled_work_labels_used(
        self,
        built: builder.PayloadBuild,
    ) -> None:
        reviewed = self.read(built.reviewed_labels_path)
        self.assertEqual({
            "schema_version": reviewed_labels.SCHEMA_VERSION,
            "status": "missing",
            "survey_id": SURVEY_ID,
            "input_revision": None,
            "variables": [],
        }, reviewed)
        shared = self.read(built.shared_path)
        work = next(row for row in shared["columns"]
                    if row["variable"] == "q_work")
        self.assertEqual("Worked for pay or profit last week",
                         work["source_variable_label"])
        self.assertIsNone(work["reviewed_variable_label"])
        self.assertEqual("Worked for pay or profit last week",
                         work["effective_variable_label"])
        self.assertEqual("assembled_data", work["variable_label_source"])
        self.assertEqual("source", work["label_review_status"])
        self.assertEqual([], work["label_issues"])

        categories = self.read(built.categorical_profiles_path)
        answers = next(row for row in categories["columns"]
                       if row["variable"] == "q_work")["values"]
        self.assertEqual(["Yes", "No"],
                         [row["source_value_label"] for row in answers])
        self.assertEqual(["Yes", "No"],
                         [row["effective_value_label"] for row in answers])
        self.assertTrue(all(row["reviewed_value_label"] is None
                            for row in answers))
        self.assertTrue(all(row["value_label_source"] == "assembled_data"
                            for row in answers))
        self.assertTrue(all(row["label_review_status"] == "source"
                            for row in answers))
        self.assertTrue(all(row["label_issues"] == [] for row in answers))

    def approval_identity(self, built: builder.PayloadBuild,
                          result_revision: str) -> dict:
        shared = self.read(built.shared_path)
        return {
            "survey_id": shared["survey"]["id"],
            "input_revision": copy.deepcopy(shared["input_revision"]),
            "shared_payload_sha256": hashlib.sha256(
                built.shared_path.read_bytes()
            ).hexdigest(),
            "result_revision": result_revision,
            "approval_scope": "complete",
        }

    def test_builds_stable_complete_relative_payload(self) -> None:
        self.plant()
        seed = self.build()
        dependencies = {
            "age": self.approval_identity(seed, "a" * 64),
            "icls_v": self.approval_identity(seed, "b" * 64),
        }
        first = self.build(approved_dependencies=dependencies)
        second = self.build(approved_dependencies=dependencies)
        self.assertEqual(first.revision, second.revision)
        self.assertEqual(first.root, second.root)
        self.assertEqual(first, builder.load_current_payload(self.survey))

        shared = self.read(first.shared_path)
        task = self.read(first.task_paths["lstatus"])
        categories = self.read(first.categorical_profiles_path)
        self.assertEqual(SURVEY_ID, shared["survey"]["id"])
        self.assertEqual("person", shared["scope"]["row_unit"])
        self.assertEqual(["hhid", "pid"], shared["scope"]["row_key"])
        self.assertEqual(list(self.frame().columns),
                         [row["variable"] for row in shared["columns"]])
        self.assertEqual("binary", shared["columns"][0]["rule_based_type"])
        self.assertEqual(dependencies, shared["approved_dependencies"])
        by_variable = {row["variable"]: row for row in categories["columns"]}
        for identifier in ("hhid", "pid"):
            self.assertEqual("withheld", by_variable[identifier]["status"])
            self.assertEqual("row_identifier_values_not_enumerated",
                             by_variable[identifier]["withheld_reason"])
            self.assertEqual([], by_variable[identifier]["values"])
            inventory = next(row for row in shared["columns"]
                             if row["variable"] == identifier)
            self.assertIsNone(inventory["min"])
            self.assertIsNone(inventory["max"])
            self.assertIsNone(inventory["mean"])
        self.assertEqual("lstatus", task["variable"])
        self.assertEqual("lstatus", task["output"]["schema"]["properties"]
                         ["variable"]["const"])
        self.assertEqual(shared["input_revision"], task["input_revision"])
        self.assertNotIn("evidence_revision", task)
        self.assertNotIn("construction_revision", task)
        self.assertEqual("1.4", task["schema_version"])
        self.assertEqual({
            "policy": "required_if_available",
            "available": True,
            "structured_routing": True,
            "captures": list(builder.QUESTIONNAIRE_CAPTURES),
        }, task["questionnaire_requirements"])
        self.assertTrue(any(
            "available questionnaire" in instruction
            for instruction in task["instructions"]
        ))
        serialized = json.dumps([shared, task, categories])
        self.assertNotIn(str(self.root), serialized)

        documents = shared["questionnaires"]["documents"]
        self.assertEqual(2, len(documents))
        self.assertTrue(all(document["pages"] == 2 for document in documents))
        # CHANGED (2026-10-01, B4a item 7): before, six statements asserted
        # one crosswalk candidate (the industry lookup that the assembly
        # merges, status unapproved_candidate, and no questionnaire name in
        # it). Now the payload holds no candidate until build D, so the test
        # asserts an empty list. Owner, 2026-10-01: "yes lets remove that".
        # The questionnaire documents above stay asserted.
        self.assertEqual([], shared["crosswalk_candidates"])

    def test_routing_only_approval_cannot_become_a_dependency(self) -> None:
        self.plant()
        seed = self.build()
        identity = self.approval_identity(seed, "a" * 64)
        identity["approval_scope"] = "routing_only"
        with self.assertRaisesRegex(
            builder.PayloadBuildError, "not a complete result"
        ):
            self.build(approved_dependencies={"lstatus": identity})

    def test_build_hashes_the_confirmed_dataset_once(self) -> None:
        self.plant()
        original = plan_choices._fingerprint_with_signature
        dataset_hashes = []

        def tracked(path):
            candidate = Path(path)
            if candidate.resolve() == self.dataset.resolve():
                dataset_hashes.append(candidate)
            return original(path)

        with mock.patch.object(
            plan_choices, "_fingerprint_with_signature", side_effect=tracked
        ):
            built = self.build()
        self.assertEqual([self.dataset.resolve()],
                         [path.resolve() for path in dataset_hashes])

        shared = self.read(built.shared_path)
        plan_bytes = (self.prep / "assembly-plan.json").read_bytes()
        data_bytes = self.dataset.read_bytes()
        self.assertEqual(hashlib.sha256(plan_bytes).hexdigest(),
                         shared["input_revision"]["assembly_manifest"]["sha256"])
        self.assertEqual(hashlib.sha256(data_bytes).hexdigest(),
                         shared["input_revision"]["assembled_dataset"]["sha256"])

    def test_metadata_touch_while_profiling_keeps_identical_dataset(self) -> None:
        self.plant()
        varprofile = HARMONIZATION.parent / "varprofile"
        if str(varprofile) not in sys.path:
            sys.path.insert(0, str(varprofile))
        import python_profiles

        original = python_profiles.read_dta
        reads = 0

        def touch_after_read(path):
            nonlocal reads
            reads += 1
            result = original(path)
            if reads == 1:
                stat = self.dataset.stat()
                os.utime(
                    self.dataset,
                    ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000),
                )
            return result

        with mock.patch.object(
            python_profiles, "read_dta", side_effect=touch_after_read
        ):
            built = self.build()

        self.assertTrue(built.shared_path.is_file())
        self.assertEqual(2, reads)
        self.assertEqual(
            plan_choices.dataset_stat_signature(self.dataset),
            built.dataset_stat,
        )

    def test_just_confirmed_token_avoids_a_second_dataset_hash(self) -> None:
        self.plant()
        original = plan_choices._fingerprint_with_signature
        dataset_hashes = []

        def tracked(path):
            candidate = Path(path)
            if candidate.resolve() == self.dataset.resolve():
                dataset_hashes.append(candidate)
            return original(path)

        with mock.patch.object(
            plan_choices, "_fingerprint_with_signature", side_effect=tracked
        ):
            page = SimpleNamespace(
                facts={"state": "assembled", "path": str(self.dataset)},
                tasks=SimpleNamespace(survey=self.survey),
            )
            status = harmonize.on_yes(
                harmonize.plan_page.Screen(say=lambda _line: None), page
            )
            self.assertEqual(0, status)
            confirmation = status.confirmation
            built = builder.build_and_persist_lstatus_payload(
                self.survey, confirmation=confirmation
            )
            loaded = builder.load_current_payload(
                self.survey, confirmation=confirmation
            )

        self.assertEqual(built.revision, loaded.revision)
        self.assertEqual([self.dataset.resolve()], [
            path.resolve() for path in dataset_hashes
        ])
        self.assertEqual(
            confirmation.stat_signature, built.dataset_stat
        )

    def test_general_variable_uses_questionnaire_only_when_ambiguous(self) -> None:
        self.plant()
        built = builder.build_and_persist_payload(
            self.survey,
            section="DEM",
            assigned_variables=("age",),
        )
        task = self.read(built.task_paths["age"])
        self.assertEqual({
            "policy": "required_on_ambiguity",
            "available": True,
            "structured_routing": False,
            "captures": list(builder.QUESTIONNAIRE_CAPTURES),
        }, task["questionnaire_requirements"])
        self.assertTrue(any(
            "profile or metadata" in instruction
            for instruction in task["instructions"]
        ))
        self.assertIn("questions", task["output"]["schema"]["required"])
        self.assertIn("bindings", task["output"]["schema"]["required"])
        input_kinds = {
            next(iter(choice["properties"]))
            for choice in task["output"]["schema"]["$defs"]["input"]["oneOf"]
        }
        self.assertNotIn("question_id", input_kinds)

    def test_free_text_categories_are_withheld_but_codes_are_enumerated(self) -> None:
        self.plant()
        built = self.build()
        raw = built.categorical_profiles_path.read_text(encoding="utf-8")
        profiles = {row["variable"]: row
                    for row in json.loads(raw)["columns"]}
        names = profiles["respondent_name"]
        self.assertEqual("withheld", names["status"])
        self.assertEqual("free_text_values_not_enumerated", names["withheld_reason"])
        self.assertEqual(2, names["distinct_nonmissing"])
        self.assertEqual([], names["values"])
        self.assertNotIn("Alice", raw)
        self.assertNotIn("Bob", raw)

        digit = profiles["digit_code"]
        self.assertEqual("enumerated", digit["status"])
        self.assertEqual(["01", "02"],
                         [row["raw_value"] for row in digit["values"]])
        work = profiles["q_work"]
        self.assertEqual("enumerated", work["status"])
        self.assertEqual(["Yes", "No"],
                         [row["source_value_label"] for row in work["values"]])
        self.assertEqual(["Yes", "No"],
                         [row["value_label"] for row in work["values"]])
        self.assertTrue(all(row["value_label_source"] == "assembled_data"
                            for row in work["values"]))
        self.assertTrue(all(row["label_issues"] == []
                            for row in work["values"]))

    def test_append_without_workbook_keeps_assembled_labels(self) -> None:
        import assembly

        self.plant()
        first = self.frame()
        first["wave"] = 1
        second = self.frame()
        second["wave"] = 2
        labels = {
            "hhid": "Household identifier",
            "pid": "Person line number",
            "respondent_name": "Respondent name",
            "digit_code": "Two-character response code",
            "q_work": "Worked for pay or profit last week",
            "age": "Age in completed years",
            "weight": "Person weight",
            "wave": "Survey wave",
        }
        value_labels = {"q_work": {1: "Yes", 2: "No"}}
        _write_dta(self.stata / "persons.dta", first, labels=labels,
                   value_labels=value_labels)
        _write_dta(self.stata / "persons_wave2.dta", second, labels=labels,
                   value_labels=value_labels)
        assembled = pd.concat([first, second], ignore_index=True)
        _write_dta(self.dataset, assembled, labels=labels,
                   value_labels=value_labels)
        plan = self.read(self.prep / "assembly-plan.json")
        plan["master_key"] = ["hhid", "pid", "wave"]
        plan["append_key"] = ["hhid", "pid", "wave"]
        plan["shared_period_column"] = "wave"
        plan["period_order_read"] = [1, 2]
        plan["steps"] = [{
            "n": 1,
            "operation": "append",
            "input": "persons_wave2.dta",
            "key": ["hhid", "pid", "wave"],
            "left_key": ["hhid", "pid", "wave"],
            "right_key": ["hhid", "pid", "wave"],
            "level": "person_period",
        }]
        plan["keys"] = [{
            "dataset": "persons.dta",
            "key": ["hhid", "pid", "wave"],
            "level": "person_period",
            "grain": "person_period",
        }]
        plan["stata"]["final_run"]["plan_fingerprint"] = \
            assembly.plan_fingerprint(plan)
        plan["stata"]["final_run"]["final"] = {
            "rows": len(assembled), "columns": len(assembled.columns),
        }
        (self.prep / "assembly-plan.json").write_text(
            json.dumps(plan, indent=2) + "\n", encoding="utf-8"
        )
        plan_choices.save_dataset(self.survey, self.dataset)
        # There is no profile receipt in this case. The confirmed assembled
        # dataset remains the source of its own labels even when a current raw
        # input has drifted and no reviewed-label overlay can be used.
        changed_second = second.drop(columns=["q_work"])
        _write_dta(
            self.stata / "persons_wave2.dta",
            changed_second,
            labels={name: label for name, label in labels.items()
                    if name != "q_work"},
            value_labels={},
        )

        self.assert_assembled_work_labels_used(self.build())

    def test_string_value_echoes_do_not_authorize_enumeration(self) -> None:
        frame = pd.DataFrame({"sex_code": ["M", "F", "M", "F"]})
        records = [{
            "variable": "sex_code",
            "storage_type": "str1",
            "variable_label": "Sex code",
            "display_format": "%1s",
            "value_label_name": "",
            "total_obs": 4,
            "nonmissing": 4,
            "missing": 0,
            "distinct_nonmissing": 2,
            "mean": None,
            "min": None,
            "max": None,
            "rule_based_type": "binary_string",
            "classification_reason": "two string values",
            "review_flag": "",
        }]

        for source_labels in ({"M": "M", "F": "F"},
                              {"M": "", "F": "   "}):
            with self.subTest(source_labels=source_labels):
                metadata = SimpleNamespace(
                    variable_value_labels={"sex_code": source_labels}
                )
                _, categories = builder._profiles(
                    frame, metadata, records, row_key=[]
                )

                self.assertEqual("withheld", categories[0]["status"])
                self.assertEqual(
                    "free_text_values_not_enumerated",
                    categories[0]["withheld_reason"],
                )
                self.assertEqual([], categories[0]["values"])

    def test_reviewed_labels_overlay_blank_assembled_metadata(self) -> None:
        self.plant()
        self.strip_assembled_work_labels()
        self.write_reviewed_workbook()

        built = self.build()
        shared = self.read(built.shared_path)
        categories = self.read(built.categorical_profiles_path)
        work = next(row for row in shared["columns"]
                    if row["variable"] == "q_work")
        self.assertEqual("", work["source_variable_label"])
        self.assertEqual("Worked last week", work["reviewed_variable_label"])
        self.assertEqual("Worked last week", work["effective_variable_label"])
        self.assertEqual("Worked last week", work["variable_label"])
        self.assertEqual("human_reviewed", work["variable_label_source"])

        values = next(row for row in categories["columns"]
                      if row["variable"] == "q_work")["values"]
        self.assertEqual(["Yes", "No"],
                         [row["effective_value_label"] for row in values])
        self.assertTrue(all(row["source_value_label"] == "" for row in values))
        self.assertTrue(all(row["value_label_source"] == "human_reviewed"
                            for row in values))
        serialized = json.dumps([shared, categories,
                                 self.read(built.reviewed_labels_path)])
        self.assertNotIn("SECRET REVIEW NOTE", serialized)
        self.assertNotIn(str(self.root), serialized)

    def test_review_snapshot_missing_an_included_dataset_falls_back(self) -> None:
        self.plant()
        workbook = self.write_reviewed_workbook()
        book = openpyxl.load_workbook(workbook)
        profile = book[workbook_labels.PROFILE_SHEET]
        for row in range(profile.max_row, 1, -1):
            if profile.cell(row, 1).value == "industry_codes.dta":
                profile.delete_rows(row)
        book.save(workbook)
        book.close()

        built = self.build()
        self.assert_assembled_work_labels_used(built)
        self.assertNotIn("Worked last week",
                         json.dumps([self.read(built.shared_path),
                                     self.read(built.categorical_profiles_path),
                                     self.read(built.reviewed_labels_path)]))

    def test_review_snapshot_missing_one_column_keeps_the_other_labels(self) -> None:
        self.plant()
        workbook = self.write_reviewed_workbook()
        book = openpyxl.load_workbook(workbook)
        profile = book[workbook_labels.PROFILE_SHEET]
        for row in range(profile.max_row, 1, -1):
            if (profile.cell(row, 1).value == "industry_codes.dta"
                    and profile.cell(row, 2).value == "industry_name"):
                profile.delete_rows(row)
        book.save(workbook)
        book.close()

        # CHANGED (2026-09-29, raw inputs): the lineage takes its columns from
        # the workbook, not from the raw files. A column that the workbook
        # lacks gets no reviewed label, and the other reviewed labels stay.
        built = self.build()
        self.assertEqual("ready", self.read(built.reviewed_labels_path)["status"])

    def test_reviewed_label_refresh_failure_uses_assembled_labels(self) -> None:
        self.plant()
        self.write_reviewed_workbook(
            variable_label="STALE REVIEWED VARIABLE LABEL",
            value_one="STALE REVIEWED VALUE ONE",
            value_two="STALE REVIEWED VALUE TWO",
        )
        with mock.patch.object(
                builder.reviewed_labels, "write_artifact",
                side_effect=PermissionError("locked workbook")):
            built = self.build()
        self.assert_assembled_work_labels_used(built)
        serialized = "\n".join(
            path.read_text(encoding="utf-8")
            for path in built.root.rglob("*.json")
        )
        self.assertNotIn("STALE REVIEWED", serialized)

    def test_missing_overlay_resumes_with_malformed_external_files(self) -> None:
        self.plant()
        built = self.build()
        self.assert_assembled_work_labels_used(built)

        external = reviewed_labels.artifact_path(self.survey)
        external.write_text("{not-json", encoding="utf-8")
        self.assertEqual(built, builder.load_current_payload(self.survey))

        workbook = workbook_labels.prep_workbook_path(self.survey)
        assert workbook is not None
        workbook.parent.mkdir(parents=True, exist_ok=True)
        workbook.write_bytes(b"not-an-xlsx")

        self.assertEqual(built, builder.load_current_payload(self.survey))

    def test_unmarked_workbook_label_is_not_given_guessed_provenance(self) -> None:
        self.plant()
        self.strip_assembled_work_labels()
        path = workbook_labels.prep_workbook_path(self.survey)
        assert path is not None
        path.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.Workbook()
        profile = book.active
        profile.title = workbook_labels.PROFILE_SHEET
        profile.append([
            "source_dataset", "variable", "variable_label", "storage_type",
        ])
        for name in self.frame().columns:
            profile.append([
                "persons.dta", name,
                "Worked last week" if name == "q_work" else None,
                "str20" if name in {"respondent_name", "digit_code"}
                else "double",
            ])
        profile.append([
            "industry_codes.dta", "industry_code", None, "double",
        ])
        profile.append([
            "industry_codes.dta", "industry_name", None, "str1",
        ])
        values = book.create_sheet(workbook_labels.VALUES_SHEET)
        values.append([
            "source_dataset", "variable", "raw_value", "value_label",
        ])
        book.save(path)
        book.close()
        self.write_profile_receipt(path)

        built = self.build()
        reviewed_document = self.read(built.reviewed_labels_path)
        self.assertEqual([], reviewed_document["variables"])
        shared = self.read(built.shared_path)
        work = next(row for row in shared["columns"]
                    if row["variable"] == "q_work")
        self.assertEqual("", work["effective_variable_label"])
        self.assertEqual("missing", work["variable_label_source"])

    def test_reviewed_labels_do_not_authorize_string_code_enumeration(self) -> None:
        self.plant(extra_columns={"sex_code": ["M", "F", "M", "F"]})
        workbook = self.write_reviewed_workbook()
        book = openpyxl.load_workbook(workbook)
        book[workbook_labels.PROFILE_SHEET].append([
            "persons.dta", "sex_code", "Sex of respondent", "str1",
            "reviewed", "", "",
        ])
        values = book[workbook_labels.VALUES_SHEET]
        values.append(["persons.dta", "sex_code", "M", "Male", "string",
                       "reviewed", "", 2])
        values.append(["persons.dta", "sex_code", "F", "Female", "string",
                       "reviewed", "", 2])
        book.save(workbook)
        book.close()

        built = self.build()
        categories = self.read(built.categorical_profiles_path)
        sex = next(row for row in categories["columns"]
                   if row["variable"] == "sex_code")
        self.assertEqual("withheld", sex["status"])
        self.assertEqual("free_text_values_not_enumerated",
                         sex["withheld_reason"])
        self.assertEqual([], sex["values"])

    def test_reviewed_person_names_remain_withheld(self) -> None:
        self.plant()
        workbook = self.write_reviewed_workbook()
        book = openpyxl.load_workbook(workbook)
        profile = book[workbook_labels.PROFILE_SHEET]
        for row in range(2, profile.max_row + 1):
            if profile.cell(row, 2).value == "respondent_name":
                profile.cell(row, 3).value = "Respondent name"
                profile.cell(row, 5).value = "reviewed"
                break
        values = book[workbook_labels.VALUES_SHEET]
        values.append(["persons.dta", "respondent_name", "Alice",
                       "First respondent", "string", "reviewed", "", 2])
        values.append(["persons.dta", "respondent_name", "Bob",
                       "Second respondent", "string", "reviewed", "", 2])
        book.save(workbook)
        book.close()

        built = self.build()
        reviewed = self.read(built.reviewed_labels_path)
        respondent = next(
            row for row in reviewed["variables"]
            if row["source_variable"] == "respondent_name"
        )
        self.assertEqual(
            {"string:Alice", "string:Bob"},
            {row["code_identity"] for row in respondent["value_labels"]},
        )
        raw = built.categorical_profiles_path.read_text(encoding="utf-8")
        names = next(
            row for row in json.loads(raw)["columns"]
            if row["variable"] == "respondent_name"
        )
        self.assertEqual("withheld", names["status"])
        self.assertEqual("free_text_values_not_enumerated",
                         names["withheld_reason"])
        self.assertEqual([], names["values"])
        self.assertNotIn("Alice", raw)
        self.assertNotIn("Bob", raw)

    def test_reviewed_string_codes_keep_whitespace_identity(self) -> None:
        self.plant(extra_columns={"sex_code": ["M", " M", "M", " M"]})
        workbook = self.write_reviewed_workbook()
        book = openpyxl.load_workbook(workbook)
        book[workbook_labels.PROFILE_SHEET].append([
            "persons.dta", "sex_code", "Sex code", "str2",
            "reviewed", "", "",
        ])
        values = book[workbook_labels.VALUES_SHEET]
        values.append(["persons.dta", "sex_code", "M", "No leading space",
                       "string", "reviewed", "", 2])
        values.append(["persons.dta", "sex_code", " M", "Leading space",
                       "string", "reviewed", "", 2])
        book.save(workbook)
        book.close()

        built = self.build()
        categories = self.read(built.categorical_profiles_path)
        sex = next(row for row in categories["columns"]
                   if row["variable"] == "sex_code")
        self.assertEqual("withheld", sex["status"])
        self.assertEqual("free_text_values_not_enumerated",
                         sex["withheld_reason"])
        self.assertEqual([], sex["values"])

    def test_assembled_labels_win_over_conflicting_reviewed_labels(self) -> None:
        self.plant()
        self.write_reviewed_workbook(
            variable_label="Different interpretation",
            value_one="Definitely not yes",
        )
        built = self.build()
        shared = self.read(built.shared_path)
        categories = self.read(built.categorical_profiles_path)
        work = next(row for row in shared["columns"]
                    if row["variable"] == "q_work")
        self.assertEqual("Worked for pay or profit last week",
                         work["effective_variable_label"])
        self.assertEqual("assembled_data", work["variable_label_source"])
        self.assertIn("reviewed_label_differs_from_assembled_source",
                      work["label_issues"])
        one = next(row for row in next(
            row for row in categories["columns"]
            if row["variable"] == "q_work")["values"]
            if row["code_identity"]
            == reviewed_labels.code_identity(1, "numeric"))
        self.assertEqual("Yes", one["effective_value_label"])
        self.assertEqual("assembled_data", one["value_label_source"])

    def test_explicit_rejections_veto_inherited_assembled_labels(self) -> None:
        self.plant()
        workbook = self.write_reviewed_workbook()
        book = openpyxl.load_workbook(workbook)
        profile = book[workbook_labels.PROFILE_SHEET]
        for row in range(2, profile.max_row + 1):
            if (profile.cell(row, 1).value == "persons.dta"
                    and profile.cell(row, 2).value == "q_work"):
                profile.cell(row, 6).value = "rejected"
        values = book[workbook_labels.VALUES_SHEET]
        for row in range(2, values.max_row + 1):
            if (values.cell(row, 1).value == "persons.dta"
                    and values.cell(row, 2).value == "q_work"
                    and values.cell(row, 3).value == 1):
                values.cell(row, 7).value = "rejected"
        book.save(workbook)
        book.close()

        built = self.build()
        artifact = self.read(built.reviewed_labels_path)
        raw_work = next(
            row for row in artifact["variables"]
            if row["source_variable"] == "q_work"
        )
        self.assertTrue(raw_work["variable_label_rejected"])
        self.assertEqual(
            [reviewed_labels.code_identity(1, "numeric")],
            [row["code_identity"]
             for row in raw_work["rejected_value_labels"]],
        )

        shared = self.read(built.shared_path)
        work = next(row for row in shared["columns"]
                    if row["variable"] == "q_work")
        self.assertEqual("Worked for pay or profit last week",
                         work["source_variable_label"])
        self.assertEqual("", work["effective_variable_label"])
        self.assertEqual("rejected", work["variable_label_source"])
        self.assertEqual("rejected", work["label_review_status"])

        categories = self.read(built.categorical_profiles_path)
        answers = next(row for row in categories["columns"]
                       if row["variable"] == "q_work")["values"]
        one = next(
            row for row in answers
            if row["code_identity"]
            == reviewed_labels.code_identity(1, "numeric")
        )
        two = next(
            row for row in answers
            if row["code_identity"]
            == reviewed_labels.code_identity(2, "numeric")
        )
        self.assertEqual("Yes", one["source_value_label"])
        self.assertEqual("", one["effective_value_label"])
        self.assertEqual("rejected", one["value_label_source"])
        self.assertEqual("No", two["effective_value_label"])
        self.assertEqual("assembled_data", two["value_label_source"])

    def test_label_only_change_invalidates_then_revisions_payload(self) -> None:
        self.plant()
        self.strip_assembled_work_labels()
        workbook = self.write_reviewed_workbook()
        first = self.build()
        self.assertEqual("ready", self.read(first.reviewed_labels_path)["status"])
        first_inputs = first.input_revision
        first_task = self.read(first.task_paths["lstatus"])
        old_approval = {"age": self.approval_identity(first, "f" * 64)}

        book = openpyxl.load_workbook(workbook)
        book[workbook_labels.PROFILE_SHEET].cell(2 + 4, 3).value = \
            "Worked during the reference week"
        book.save(workbook)
        book.close()

        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "reviewed labels changed"):
            builder.load_current_payload(self.survey)
        second = self.build(approved_dependencies=old_approval)
        second_task = self.read(second.task_paths["lstatus"])
        self.assertNotEqual(first.revision, second.revision)
        self.assertEqual(first_inputs, second.input_revision)
        first_shared = first_task["shared_payload"]["sha256"]
        second_shared = second_task["shared_payload"]["sha256"]
        self.assertNotEqual(first_shared, second_shared)

        proposal = self.read(
            Path(__file__).parent / "schema_fixtures" / "age-exact.json"
        )
        proposal["input_revision"] = first_inputs
        proposal["shared_payload_sha256"] = first_shared
        envelope = {"variable": "age", "proposal": proposal}
        with self.assertRaisesRegex(
                proposal_transport.ProposalTransportError,
                "different shared payload"):
            proposal_transport.decode_submission(
                envelope,
                expected_variable="age",
                available_columns=["raw_value"],
                proposal_schema=proposal_transport.load_output_schema("age"),
                expected_input_revision=second.input_revision,
                expected_shared_payload_sha256=second_shared,
            )

        proposal["shared_payload_sha256"] = second_shared
        decoded, validation = proposal_transport.decode_submission(
            envelope,
            expected_variable="age",
            available_columns=["raw_value"],
            proposal_schema=proposal_transport.load_output_schema("age"),
            expected_input_revision=second.input_revision,
            expected_shared_payload_sha256=second_shared,
        )
        self.assertEqual(proposal, decoded)
        self.assertTrue(validation["schema_valid"])

    def test_questionnaire_change_revisions_payload_but_keeps_approved_result(self) -> None:
        self.plant()
        first = self.build()
        old_approval = {"age": self.approval_identity(first, "f" * 64)}

        _write_pdf(self.master / "Doc" / "Questionnaires" / "Labor Form.pdf", 3)

        second = self.build(approved_dependencies=old_approval)
        self.assertNotEqual(first.revision, second.revision)
        self.assertEqual(
            old_approval, self.read(second.shared_path)["approved_dependencies"]
        )

    def test_unrelated_runtime_revision_does_not_enter_payload_identity(self) -> None:
        self.plant()
        first = self.build()
        old_approval = {"age": self.approval_identity(first, "f" * 64)}
        second = self.build(approved_dependencies=old_approval)
        self.assertEqual(old_approval,
                         self.read(second.shared_path)["approved_dependencies"])

    def test_payload_identity_does_not_read_runtime_code(self) -> None:
        self.plant()
        original = Path.read_bytes
        code_reads = []

        def tracked(path):
            candidate = Path(path)
            if candidate.suffix == ".py":
                code_reads.append(candidate)
            return original(candidate)

        with mock.patch.object(Path, "read_bytes", tracked):
            self.build()
        self.assertEqual([], code_reads)

    def test_a_changed_or_missing_raw_input_keeps_the_payload(self) -> None:
        self.plant()
        self.strip_assembled_work_labels()
        self.write_reviewed_workbook()
        first = self.build()
        self.assertEqual("ready", self.read(first.reviewed_labels_path)["status"])

        changed = self.frame()
        changed["q_work"] = changed["q_work"].map({1: 2, 2: 1})
        _write_dta(self.stata / "persons.dta", changed)
        # CHANGED (2026-09-29, raw inputs): the payload reads only the
        # confirmed assembled dataset and never opens a raw input file, so a
        # change to a raw file or its name map leaves the payload usable and
        # keeps the reviewed labels (the owner ruled that labels are trusted).
        self.assertEqual(first, builder.load_current_payload(self.survey))
        # A raw input that is gone does not stop the payload either.
        (self.stata / "persons.dta").unlink()
        self.assertEqual(first, builder.load_current_payload(self.survey))
        second = self.build()
        self.assertEqual("ready",
                         self.read(second.reviewed_labels_path)["status"])

    def test_a_name_mapping_change_keeps_the_payload(self) -> None:
        self.plant()
        self.strip_assembled_work_labels()
        sidecar = Path(f"{self.stata / 'persons.dta'}.names.json")
        sidecar.write_text('{"revision": 1}', encoding="utf-8")
        self.write_reviewed_workbook()
        first = self.build()
        self.assertEqual("ready", self.read(first.reviewed_labels_path)["status"])

        sidecar.write_text('{"revision": 2}', encoding="utf-8")
        # CHANGED (2026-09-29, raw inputs): the payload reads only the
        # confirmed assembled dataset and never opens a raw input file, so a
        # change to a raw file or its name map leaves the payload usable and
        # keeps the reviewed labels (the owner ruled that labels are trusted).
        self.assertEqual(first, builder.load_current_payload(self.survey))

    def test_a_new_name_mapping_keeps_the_payload(self) -> None:
        self.plant()
        self.strip_assembled_work_labels()
        self.write_reviewed_workbook()
        first = self.build()
        self.assertEqual("ready", self.read(first.reviewed_labels_path)["status"])

        sidecar = Path(f"{self.stata / 'persons.dta'}.names.json")
        sidecar.write_text('{"revision": 1}', encoding="utf-8")
        # CHANGED (2026-09-29, raw inputs): the payload reads only the
        # confirmed assembled dataset and never opens a raw input file, so a
        # change to a raw file or its name map leaves the payload usable and
        # keeps the reviewed labels (the owner ruled that labels are trusted).
        self.assertEqual(first, builder.load_current_payload(self.survey))

    def test_withheld_string_profile_reports_review_conflict_privately(self) -> None:
        frame = pd.DataFrame({"sex_code": ["M", "F", "M", "F"]})
        metadata = SimpleNamespace(variable_value_labels={"sex_code": {}})
        records = [{
            "variable": "sex_code",
            "storage_type": "str1",
            "variable_label": "Sex code",
            "display_format": "%1s",
            "value_label_name": "",
            "total_obs": 4,
            "nonmissing": 4,
            "missing": 0,
            "distinct_nonmissing": 2,
            "mean": None,
            "min": None,
            "max": None,
            "rule_based_type": "binary_string",
            "classification_reason": "two string values",
            "review_flag": "",
        }]

        _, profiles = builder._profiles(
            frame,
            metadata,
            records,
            row_key=[],
            reviewed_label_issues={
                "sex_code": ["conflicting_reviewed_labels"]
            },
        )

        self.assertEqual("withheld", profiles[0]["status"])
        self.assertEqual([], profiles[0]["values"])
        self.assertEqual(
            ["conflicting_reviewed_labels"], profiles[0]["label_issues"]
        )
        rendered = json.dumps(profiles)
        self.assertNotIn('"M"', rendered)
        self.assertNotIn('"F"', rendered)

    def test_refuses_untrusted_assembly_and_preserves_current(self) -> None:
        self.plant()
        built = self.build()
        current = built.root.parent / builder.CURRENT_NAME
        before = current.read_bytes()
        plan = json.loads((self.prep / "assembly-plan.json").read_text())
        plan["status"] = "planned"
        (self.prep / "assembly-plan.json").write_text(json.dumps(plan))
        # CHANGED (2026-10-30, assembled.dta only): a plan that is not
        # assembled no longer refuses ("not in assembled status"), so the
        # build runs. A missing assembled.dta still refuses, and the current
        # payload stays. Owner, 2026-10-30: "The harmonization should only check assembled.dta".
        self.build()
        before = current.read_bytes()
        dataset = self.prep / "assembly" / "assembled.dta"
        dataset.unlink()
        with self.assertRaises(builder.PayloadBuildError):
            self.build()
        self.assertEqual(before, current.read_bytes())

    def test_a_plan_that_leaves_datasets_out_with_no_join_builds(self) -> None:
        """NEW (2026-10-30). Prep saves assembled.dta without the datasets
        that have no join, so the payload builds and the start of the run
        names them in one flag line. The plans of 2026-10-29 also say
        incomplete. The other refusals stay."""
        import assembly

        self.plant()
        plan_path = self.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["no_join"] = [{"dataset": "p_educ.dta", "status": "no_join",
                            "reason": "invented"}]
        plan["incomplete"] = True
        plan["stata"]["final_run"]["plan_fingerprint"] = \
            assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        self.build()
        self.assertEqual("assembled.dta leaves out 1 dataset with no join to "
                         "the master: p_educ.dta. Its variables are not in "
                         "the data.", builder.no_join_flag(self.survey))
        saved_run = dict(plan["stata"], status="not_run")
        # CHANGED (2026-10-30, assembled.dta only): these five plans refused
        # before, with "not in assembled status", "no successful final saved
        # run", "different assembly plan" and "incomplete assembly". The
        # payload reads assembled.dta now, so each one builds. Owner, 2026-10-30: "The harmonization should only check assembled.dta".
        for change in (
                {"status": "incomplete"},
                {"stata": saved_run},
                {"no_join": [{"dataset": "p_health.dta",
                               "status": "no_join"}]},
                {"no_join": []},
                {"no_join": [{"dataset": "persons.dta",
                               "status": "no_join"}]}):
            with self.subTest(change=change):
                plan_path.write_text(json.dumps(dict(plan, **change)),
                                     encoding="utf-8")
                self.build()
        self.assertEqual("", builder.no_join_flag(self.survey))

    def test_refuses_plan_and_reviewed_label_survey_id_mismatch(self) -> None:
        import assembly

        self.plant()
        plan_path = self.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["survey"] = "OTHER_2024_LFS"
        plan["stata"]["final_run"]["plan_fingerprint"] = \
            assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "name different surveys"):
            self.build()

    def test_refuses_a_nonunique_row_key(self) -> None:
        self.plant(duplicate_key=True)
        with self.assertRaisesRegex(builder.PayloadBuildError, "row key is not unique"):
            self.build()

    def test_builder_refuses_symlinked_payload_output(self) -> None:
        self.plant()
        output_root = builder.plan_choices.plan_file(self.survey).parent
        output_root.mkdir(parents=True, exist_ok=True)
        outside = self.root / "outside-payload-output"
        outside.mkdir()
        (output_root / builder.PAYLOAD_FOLDER).symlink_to(
            outside, target_is_directory=True
        )
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "symlink or junction"):
            self.build()
        self.assertEqual([], list(outside.iterdir()))

    def test_builder_refuses_symlinked_assembled_dataset(self) -> None:
        self.plant()
        outside = self.root / "outside-assembly.dta"
        outside.write_bytes(self.dataset.read_bytes())
        self.dataset.unlink()
        self.dataset.symlink_to(outside)

        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "symlink or junction"):
            self.build()

    def test_builder_refuses_symlinked_prep_tree(self) -> None:
        self.plant()
        outside = self.root / "outside-prep"
        self.prep.rename(outside)
        self.prep.symlink_to(outside, target_is_directory=True)

        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "symlink or junction"):
            self.build()

    def test_current_refuses_changed_questionnaire(self) -> None:
        self.plant()
        self.build()
        _write_pdf(self.master / "Doc" / "Questionnaires" / "Labor Form.pdf", 3)
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "questionnaire set changed"):
            builder.load_current_payload(self.survey)

    def test_post_model_loader_refuses_changed_shared_or_task_artifacts(self) -> None:
        """A saved model answer cannot run against payload bytes it never saw."""
        self.plant()
        built = self.build()
        shared, tasks = builder.load_verified_payload_records(
            built, ("lstatus",)
        )
        self.assertEqual(SURVEY_ID, shared["survey"]["id"])
        self.assertEqual("lstatus", tasks["lstatus"]["variable"])

        for ref in (builder.SHARED_NAME, "tasks/lstatus.json"):
            with self.subTest(ref=ref):
                artifact = built.root / ref
                original = artifact.read_bytes()
                try:
                    artifact.write_bytes(original + b" ")
                    with self.assertRaisesRegex(
                        builder.PayloadBuildError, "payload artifact changed"
                    ):
                        builder.load_verified_payload_records(built, ("lstatus",))
                finally:
                    artifact.write_bytes(original)

    def test_current_and_manifest_cannot_traverse(self) -> None:
        self.plant()
        built = self.build()
        current_path = built.root.parent / builder.CURRENT_NAME
        original_current = self.read(current_path)
        tampered = dict(original_current)
        tampered["manifest_ref"] = "../manifest.json"
        current_path.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaisesRegex(builder.PayloadBuildError, "unsafe payload manifest"):
            builder.load_current_payload(self.survey)

        current_path.write_text(json.dumps(original_current), encoding="utf-8")
        manifest_path = built.root / builder.MANIFEST_NAME
        manifest = self.read(manifest_path)
        manifest["artifacts"]["../../../outside.json"] = {
            "sha256": "0" * 64,
            "size": 1,
        }
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        original_current["manifest_sha256"] = hashlib.sha256(
            manifest_path.read_bytes()).hexdigest()
        current_path.write_text(json.dumps(original_current), encoding="utf-8")
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "manifest payload failed local validation|unsafe artifact"):
            builder.load_current_payload(self.survey)

    def test_fake_model_end_to_end_saves_only_a_repaired_lstatus_proposal(self) -> None:
        self.plant(extra_columns={
            "q1": [1, 2, 1, 2],
            "q2": [1, 1, 2, 2],
        })
        built = self.build()
        current = builder.load_current_payload(self.survey)
        self.assertEqual(built, current)

        shared = self.read(current.shared_path)
        documents = shared["questionnaires"]["documents"]
        labor_document = next(
            item for item in documents if item["ref"].endswith("Labor Form.pdf")
        )
        proposal = self.read(
            Path(__file__).parent / "schema_fixtures" / "lstatus-routing.json"
        )
        task = self.read(current.task_paths["lstatus"])
        proposal["survey_id"] = SURVEY_ID
        proposal["input_revision"] = current.input_revision
        proposal["shared_payload_sha256"] = task["shared_payload"]["sha256"]
        for question in proposal["questions"]:
            question["document_id"] = labor_document["id"]

        invalid = copy.deepcopy(proposal)
        invalid["status"] = PRIVATE_DRAFT_VALUE
        transport = "responses_server"
        client = protocol_fakes.make_client(transport, [
            [("read_column_profiles", {"columns": ["q1", "q2"]})],
            [("read_questionnaire_pages", {
                "document_id": labor_document["id"], "pages": [1],
            })],
            [("submit_variable_proposal", {
                "variable": "lstatus", "proposal": invalid,
            })],
            [("repair_variable_proposal", {
                "variable": "lstatus", "base_revision": 1,
                "patch": [{"op": "replace", "path": "/status",
                           "value": proposal["status"]}],
            })],
            "proposal complete " + PRIVATE_DRAFT_VALUE,
        ])

        def runner_factory(_provider, system_text, tools, dispatch, *, observer=None):
            runner = protocol_fakes.build_runner(
                transport, client, system_text, tools, dispatch
            )
            self.assertTrue(runner.set_observer(observer))
            return runner

        ledger = self.root / "fake-model-usage.json"
        with mock.patch.dict(os.environ, {"GLD_USAGE_LEDGER": str(ledger)}):
            # CHANGED (2026-10-05, option B): run_lstatus_pilot, a wrapper
            # of run_variable_agent for lstatus, is gone with the lstatus
            # session, so the test calls run_variable_agent for lstatus.
            result = section_session.run_variable_agent(
                self.survey,
                current,
                variable="lstatus",
                attempt_id="fake-model-e2e",
                runner_factory=runner_factory,
            )

        persisted = self.read(result.proposal_path)
        self.assertEqual(proposal, persisted)
        validation = schema_catalog.validate_proposal(
            persisted, available_columns=current.available_columns
        )
        self.assertTrue(validation["schema_valid"])
        self.assertTrue(validation["assembly_columns_checked"])
        self.assertFalse(validation["executed"])
        self.assertFalse(validation["local_data_checked"])
        self.assertEqual(
            validation,
            {key: result.validation[key] for key in validation},
        )
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F10: a
        # citation changes no number, so the manifest check and its flag are
        # gone.
        self.assertNotIn("questionnaire_locations_checked", result.validation)
        self.assertEqual(section_session.SAVED_MESSAGE, result.message)

        initial_files = [
            block
            for item in client.requests[0]["input"]
            if isinstance(item.get("content"), list)
            for block in item["content"]
            if block.get("type") == "input_file"
        ]
        self.assertEqual(len(documents), len(initial_files))
        self.assertEqual([], client.rejections)

        replies = []
        for request in client.requests:
            for output in protocol_fakes.outputs(transport, request):
                try:
                    reply = json.loads(output)
                except ValueError:
                    continue
                if reply.get("status") in {"repair_required", "accepted"}:
                    replies.append(reply)
        # Acceptance is now the durable stop boundary. The accepted reply is
        # persisted locally and no extra model request is sent merely to echo
        # that reply back to the provider.
        self.assertEqual(["repair_required"],
                         [reply["status"] for reply in replies])
        self.assertEqual(1, replies[0]["base_revision"])
        acceptance = self.read(result.proposal_path.with_name("acceptance.json"))
        self.assertEqual("accepted", acceptance["status"])
        self.assertEqual(
            section_session._sha256(result.proposal_path),
            acceptance["proposal"]["sha256"],
        )

        log_paths = list((current.root.parent.parent / "request-log").glob("*.jsonl"))
        self.assertEqual(1, len(log_paths))
        raw_log = log_paths[0].read_text(encoding="utf-8")
        records = [json.loads(line) for line in raw_log.splitlines()]
        self.assertEqual(len(client.requests), len(records))
        self.assertEqual(
            [["read_column_profiles"], ["read_questionnaire_pages"],
             ["submit_variable_proposal"], ["repair_variable_proposal"]],
            [record["tool_calls"] for record in records],
        )
        # CHANGED (2026-10-01, B4b items 27 and 28): the allowed fields also
        # hold "variables" (the variables that the request submitted or
        # repaired) and "last_request_notice". The test now also asserts the
        # names of each line and that no line has the notice key, so it
        # asserts more than before. Owner, 2026-10-01: "why dont we specify
        # which variable was proposed? rather than variable: IND".
        allowed_log_fields = {
            "recorded_at_utc", "agent", "section", "variable", "attempt_id",
            "request_no", "status", "incomplete_reason", "input_tokens",
            "output_tokens", "reasoning_tokens", "tool_calls", "outcomes",
            "empty_reply", "elapsed_seconds", "error_type",
            "variables", "last_request_notice",
            # CHANGED (2026-10-08, s-start-speed): the line of request 1 also
            # holds the ages of the start steps. The test now also asserts
            # that only request 1 holds them and that they are numbers, so it
            # asserts more than before. Owner report, 2026-10-08: "5 minutes
            # later, it just showed EDU educat 7 talk wwaiting for the
            # gateway, request 1".
            "prep_seconds", "sign_in_seconds",
        }
        self.assertTrue(all(set(record) <= allowed_log_fields for record in records))
        for name in ("prep_seconds", "sign_in_seconds"):
            self.assertEqual([True, False, False, False],
                             [name in record for record in records])
            self.assertIsInstance(records[0][name], float)
        self.assertEqual([[], [], ["lstatus"], ["lstatus"]],
                         [record["variables"] for record in records])
        self.assertFalse(any("last_request_notice" in record for record in records))
        self.assertIn(PRIVATE_DRAFT_VALUE, json.dumps(client.store))
        self.assertNotIn(PRIVATE_DRAFT_VALUE, raw_log)
        self.assertNotIn('"q1"', raw_log)
        self.assertNotIn("Did you work", raw_log)

        attempt_files = {
            path.relative_to(result.proposal_path.parent).as_posix()
            for path in result.proposal_path.parent.rglob("*")
            if path.is_file()
        }
        self.assertEqual(
            {"task.json", "proposal.json", "acceptance.json"}, attempt_files
        )
        persisted_attempt = "\n".join(
            path.read_text(encoding="utf-8")
            for path in result.proposal_path.parent.iterdir()
            if path.is_file()
        )
        self.assertNotIn(PRIVATE_DRAFT_VALUE, persisted_attempt)


if __name__ == "__main__":
    unittest.main()
