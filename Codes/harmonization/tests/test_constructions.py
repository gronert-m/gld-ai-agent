"""The closed operations of build B2 (stage 1).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Decision E1: "The new constructions are a closed
set of operations that code runs. The model only picks one and fills its
fields." Spec S3: "Each operation has a Python-Stata parity test on invented
data" (test_construction_stata_parity.py holds the Stata runs).

Every column, code, date and value in here is invented. No model call and
no network call happen. Each rule is tested in both directions: the case
that must pass passes, and the case that must stop stops.
"""
from __future__ import annotations

import copy
from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import checker_layer as checks  # noqa: E402
import code_built  # noqa: E402
import constructions  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import template_adapter as adapter  # noqa: E402
from test_schema_catalog import base, classification_fallback, input_revision, source  # noqa: E402
from test_template_adapter import output_schema, render  # noqa: E402

NAN = float("nan")
DAY_ZERO = date(1960, 1, 1)


def days(year, month, day):
    """The Stata daily date of one invented day."""
    return float((date(year, month, day) - DAY_ZERO).days)


def millis(year, month, day, hour=0):
    """The Stata datetime (%tc) of one invented moment."""
    return days(year, month, day) * 86_400_000 + hour * 3_600_000


def date_proposal(variable="int_year", operation="date_year", column="IntDate"):
    """An invented model proposal that takes the year or the month of an
    interview date column."""
    proposal = base(variable)
    proposal["sources"] = [source(column)]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": operation,
        "source_id": column, "evidence_refs": ["e1"],
        "explanation": "The invented interview date.",
    }
    return proposal


def pad_proposal(variable="industrycat_isic", width=4, basis="documented",
                 column="raw_value"):
    """An invented two-digit rule proposal for an industry or occupation code."""
    proposal = classification_fallback(variable, detail=2)
    candidate = proposal["domain"]["source_selection"]["candidates"][0]
    candidate.update(source_id=column, transformation="two_digit_fallback")
    proposal["sources"] = [source(column)]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "operation": "pad_two_digit",
        "source_id": column, "width": width, "width_basis": basis,
        "width_note": "column label", "evidence_refs": ["e1"],
        "explanation": "The invented codes need a crosswalk; take two digits.",
    }
    return proposal


def join_proposal(variable="hhid", parts=(("DiaryID", "household", 5),
                                          ("QuarterNo", "period", 3))):
    """An invented code-built join of key parts."""
    proposal = base(variable)
    proposal["sources"] = [source(name) for name, _role, _width in parts]
    proposal["evidence"] = [code_built.code_evidence(
        "metadata", "Work/harmonization-prep/unique-id-findings.json")]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "concatenate_padded",
        "parts": [{"source_id": name, "role": role, "width": width}
                  for name, role, width in parts],
        "separator": "-", "evidence_refs": ["e1"],
        "explanation": "The parts of the confirmed key, padded and joined.",
    }
    return proposal


def derived_proposal(variable="industrycat10", version="isic_4"):
    """An invented code-built derivation from the approved detailed code."""
    proposal = base(variable)
    proposal["sources"] = []
    proposal["evidence"] = [code_built.code_evidence(
        "gld_rule", f"contract_{variable}.json")]
    proposal["domain"] = {}
    operation = ("isic_broad_group" if variable == "industrycat10"
                 else "isco_major_group")
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": operation,
        "detail_variable": catalog.CODE_INPUTS[variable], "version": version,
        "evidence_refs": ["e1"], "explanation": "The GLD map of the version.",
    }
    return proposal


def context(n, **extras):
    return {"expected_revision": input_revision(), "actual_revision": input_revision(),
            "row_ids_before": list(range(n)), "row_ids_after": list(range(n)),
            **extras}


def mapping(report):
    return next(item for item in report["findings"] if item["check"] == "mapping")


class OperationRuleTests(unittest.TestCase):
    """The Python form of each operation, one row at a time."""

    def test_the_date_form_comes_from_the_display_format(self):
        for text, kind in (("%td", "td"), ("%tdDD/NN/CCYY", "td"), ("%-td", "td"),
                           ("%tc", "tc"), ("%tcHH:MM", "tc"), ("%-tc", "tc")):
            with self.subTest(text=text):
                self.assertEqual(kind, constructions.date_kind(text))
        # The other direction: the leap-second form, the old daily form, a
        # number format, a blank and no format at all are not dates.
        for text in ("%tC", "%d", "%9.0g", "", None, "%TD", " %td"):
            with self.subTest(text=text):
                self.assertIsNone(constructions.date_kind(text))

    def test_a_daily_date_gives_its_year_and_month(self):
        value = days(2024, 3, 15)
        self.assertEqual((2024, False), constructions.date_part("date_year", value, "td"))
        self.assertEqual((3, False), constructions.date_part("date_month", value, "td"))
        self.assertEqual((1959, False), constructions.date_part("date_year", -1.0, "td"))
        self.assertEqual((100, False), constructions.date_part(
            "date_year", float(constructions.STATA_DAY_MIN), "td"))
        self.assertEqual((9999, False), constructions.date_part(
            "date_year", float(constructions.STATA_DAY_MAX), "td"))

    def test_a_datetime_gives_its_day(self):
        self.assertEqual((2024, False), constructions.date_part(
            "date_year", millis(2024, 12, 31, 23), "tc"))
        self.assertEqual((12, False), constructions.date_part(
            "date_month", millis(2024, 12, 31, 23), "tc"))
        # One millisecond before 01jan1960 is in 1959.
        self.assertEqual((1959, False), constructions.date_part("date_year", -1.0, "tc"))

    def test_a_value_that_is_not_a_date_is_missing_and_counted(self):
        for value in (days(2024, 1, 1) + 0.5, constructions.STATA_DAY_MAX + 1.0,
                      constructions.STATA_DAY_MIN - 1.0, "2024-01-01", float("inf")):
            with self.subTest(value=value):
                self.assertEqual((None, True),
                                 constructions.date_part("date_year", value, "td"))
        # A blank and a declared missing code are missing and not counted.
        for value in (None, NAN):
            self.assertEqual((None, False),
                             constructions.date_part("date_year", value, "td"))
        self.assertEqual((None, False), constructions.date_part(
            "date_year", 99.0, "td", missing_codes=[99]))

    def test_the_two_digit_rule_pads_on_the_left(self):
        cases = ((111.0, "0100"), ("0111", "0100"), (1110.0, "1100"),
                 (9811.0, "9800"), (" 111 ", "0100"), ("98", "0000"))
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual((expected, False),
                                 constructions.pad_two_digit(value, 4))
        # Owner: "1 to 98 or 100 to 9800 or 0101 to 9811 ... we can recode
        # that to 0100 to 9800". Codes 1 to 98 have the width 2.
        self.assertEqual(("9800", False), constructions.pad_two_digit(98.0, 2))
        self.assertEqual(("0100", False), constructions.pad_two_digit("1", 2))
        self.assertEqual(("0100", False), constructions.pad_two_digit(100.0, 4))

    def test_a_code_that_the_rule_cannot_format_is_missing_and_counted(self):
        for value in (1.5, "A1", 12345.0, "12345", -5.0, "1 1", float(2 ** 53)):
            with self.subTest(value=value):
                self.assertEqual((None, True), constructions.pad_two_digit(value, 4))
        for value in (None, NAN, "", "   "):
            with self.subTest(value=value):
                self.assertEqual((None, False), constructions.pad_two_digit(value, 4))
        self.assertEqual((None, False), constructions.pad_two_digit(
            99.0, 4, missing_codes=[99]))
        self.assertEqual((None, False), constructions.pad_two_digit(
            "99", 4, missing_codes=["99"]))
        # A text code compares exactly with a text missing code.
        self.assertEqual(("9900", False), constructions.pad_two_digit(
            "99", 2, missing_codes=[99]))

    def test_the_join_pads_each_part_and_keeps_a_sign_after_the_zeros(self):
        texts = [constructions.key_part_text(12.0, "DiaryID"),
                 constructions.key_part_text("3", "QuarterNo")]
        self.assertEqual("00012-003", constructions.concatenate_padded(
            texts, [5, 3], ["DiaryID", "QuarterNo"]))
        self.assertEqual("0-5", constructions.concatenate_padded(
            ["-5"], [3], ["Part"]))
        # A text of spaces is a value, as Stata reads a text.
        self.assertEqual("0 ", constructions.key_part_text(" ", "Part") and
                         constructions.concatenate_padded([" "], [2], ["Part"]))

    def test_a_blank_part_gives_a_blank_key_and_a_bad_part_stops(self):
        self.assertIsNone(constructions.key_part_text(NAN, "Part"))
        self.assertIsNone(constructions.key_part_text("", "Part"))
        self.assertIsNone(constructions.concatenate_padded(
            ["12", None], [5, 3], ["DiaryID", "QuarterNo"]))
        with self.assertRaisesRegex(constructions.OperationError, "wider"):
            constructions.concatenate_padded(["123456"], [5], ["DiaryID"])
        with self.assertRaisesRegex(constructions.OperationError, "fraction"):
            constructions.key_part_text(1.5, "DiaryID")
        with self.assertRaisesRegex(constructions.OperationError, "too large"):
            constructions.key_part_text(float(2 ** 53), "DiaryID")


class OperationSchemaTests(unittest.TestCase):
    """The shapes of the output schemas and the policy registry."""

    def test_a_model_operation_validates(self):
        catalog.validate_proposal(date_proposal(), available_columns={"IntDate"})
        catalog.validate_proposal(date_proposal("int_month", "date_month"),
                                  available_columns={"IntDate"})
        catalog.validate_proposal(pad_proposal(), available_columns={"raw_value"})
        catalog.validate_proposal(pad_proposal("occup_isco"),
                                  available_columns={"raw_value"})
        catalog.validate_proposal(join_proposal(),
                                  available_columns={"DiaryID", "QuarterNo"})
        catalog.validate_proposal(derived_proposal(), available_columns=set())
        catalog.validate_proposal(derived_proposal("occup", "isco_2008"),
                                  available_columns=set())

    def test_a_variable_without_the_operation_refuses_the_shape(self):
        cases = (date_proposal("int_month", "date_year"),
                 date_proposal("age", "date_year"),
                 pad_proposal("industrycat_isic"))
        cases[2]["construction"]["operation"] = "date_year"
        for proposal in cases:
            with self.subTest(variable=proposal["variable"]):
                with self.assertRaises(ValidationError):
                    catalog.validate_proposal(
                        proposal, available_columns={"IntDate", "raw_value"})
        # The ISCO-68 major groups differ, so the derivation refuses them.
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(derived_proposal("occup", "isco_1968"),
                                      available_columns=set())

    def test_the_two_digit_rule_needs_two_declared_digits(self):
        proposal = pad_proposal()
        proposal["domain"]["accepted_detail_digits"] = 4
        candidate = proposal["domain"]["source_selection"]["candidates"][0]
        candidate["target_detail_digits"] = 4
        proposal["domain"]["source_selection"]["higher_detail_reviews"] = []
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(proposal, available_columns={"raw_value"})
        # The same proposal with a recode and four digits stays valid.
        recode = copy.deepcopy(proposal)
        recode["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "raw_value",
            "mapping": [{"source_codes": ["8610"], "target": "8610",
                         "evidence_refs": ["e1"]}],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "Invented four-digit code."}
        catalog.validate_proposal(recode, available_columns={"raw_value"})

    def test_the_policy_registry_refuses_a_wrong_operation(self):
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        for variable, policy in policies.items():
            catalog.policy_operations(variable, policy)
        self.assertEqual(["date_year", "arithmetic"], catalog.policy_operations(
            "int_year", policies["int_year"]))
        cases = (
            ("int_year", {**policies["int_year"], "operations": ["date_month"]},
             "not registered"),
            ("int_year", {**policies["int_year"], "operations": ["invented"]},
             "Unknown operation"),
            ("year", {**policies["year"], "operations": ["date_year"]},
             "not registered"),
            ("int_year", {**policies["int_year"], "operations": ["date_year"],
                          "allowed_strategies": ["direct_copy"]}, "does not allow"),
        )
        for variable, policy, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    catalog.policy_operations(variable, policy)

    def test_the_contract_and_the_output_schema_hold_the_operations(self):
        # The compiled menu combines domain operations with shared numeric
        # capabilities. Raw policies need not repeat the shared operation.
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        for variable, policy in policies.items():
            with self.subTest(variable=variable):
                contract = json.loads((catalog.ROOT / "contract schema"
                                       / f"contract_{variable}.json").read_text())
                expected = [name for name in catalog.OPERATIONS
                            if catalog.operation_supports(name, variable)]
                self.assertEqual(expected, contract["x-gld"].get("operations", []))
                self.assertEqual(expected, catalog.policy_operations(variable, policy))
                shapes = output_schema(variable)["properties"]["construction"]["oneOf"]
                found = {shape["properties"]["operation"]["const"]: shape
                         for shape in shapes
                         if "operation" in shape.get("properties", {})}
                self.assertEqual(expected, list(found))
                for name, shape in found.items():
                    self.assertEqual(catalog.OPERATIONS[name].code_only,
                                     shape.get("x-code-only", False))
        # A string metadata output still has no numeric operation.
        self.assertEqual([], catalog.policy_operations("survey", policies["survey"]))

    def test_the_fill_shows_only_the_model_operations(self):
        self.assertEqual(("date_year", "date_month", "pad_two_digit", "pad_full",
                          "divide_by_periods", "band_midpoint", "crosswalk",
                          "arithmetic"),
                         section_session.EXECUTABLE_OPERATIONS)
        self.assertEqual({"int_year": ["date_year", "arithmetic"],
                          "occup_isco": ["pad_two_digit", "pad_full", "crosswalk"],
                          "age": ["arithmetic"], "occup": ["arithmetic"]},
                         section_session.executable_operations(
                             ["int_year", "hhid", "occup_isco", "age", "occup"]))
        hhid = section_session.model_schema(output_schema("hhid"))
        shown = hhid["properties"]["construction"]["oneOf"]
        self.assertFalse(any(shape.get("x-code-only") for shape in shown))
        self.assertEqual(len(output_schema("hhid")["properties"]["construction"]["oneOf"]) - 1,
                         len(shown))
        year = section_session.model_schema(output_schema("int_year"))
        self.assertEqual(output_schema("int_year"), year)


class FillOpeningTests(unittest.TestCase):
    """The fill session shows the model operations of its batch and hides
    the code-only shapes (B2 plan, section 2.4). The batch runner is
    scripted, so no model call happens."""

    def setUp(self):
        import test_section_fill as fill_tests  # noqa: PLC0415
        self.case = fill_tests.SectionFillCase(methodName="setUp")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_the_opening_lists_the_operations_and_hides_the_code_only_shapes(self):
        import geo_fixtures as geo  # noqa: PLC0415
        import proposal_transport  # noqa: PLC0415
        names = ("subnatid1", "hhid", "int_year")
        self.case.build = geo.write_geo_payload(self.case, variables=names)
        find = geo.good_find()
        find["shortlist"].pop("urban")
        for name in ("hhid", "int_year"):
            find["shortlist"][name] = {"no_source": True, "reason": "Invented."}
        _result, runners = self.case.fill(
            [[geo.call("subnatid1", geo.subnatid1_recode())]],
            variables=list(names), find=find)
        opening = json.loads(runners[0].texts[0])
        self.assertEqual({"int_year": ["date_year", "arithmetic"]},
                         opening["runtime"]["executable_operations"])
        packed = opening["tasks"]["output_schemas"]
        hhid = section_session.unpack_output_schema(packed, "hhid")
        self.assertFalse(any(shape.get("x-code-only")
                             for shape in hhid["properties"]["construction"]["oneOf"]))
        self.assertNotEqual(proposal_transport.load_output_schema("hhid"), hhid)
        self.assertEqual(proposal_transport.load_output_schema("int_year"),
                         section_session.unpack_output_schema(packed, "int_year"))
        self.assertIn("date_year", json.dumps(packed))
        self.assertNotIn("concatenate_padded", json.dumps(packed))


class OperationExecutorTests(unittest.TestCase):
    """The executor runs the Python form of each operation."""

    def test_the_date_operations_give_the_interview_year_and_month(self):
        before = {"IntDate": [days(2024, 3, 15), days(2023, 12, 31), NAN,
                              days(2024, 1, 1) + 0.5]}
        formats = {"IntDate": "%td"}
        year = executor.execute_variable(
            date_proposal(), before, column_types={"IntDate": "numeric"},
            column_formats=formats)
        self.assertEqual([2024, 2023, None, None], year.result.after["int_year"])
        self.assertEqual(1, year.display["unmapped_rows"])
        self.assertEqual("date_year", year.display["operation"])
        month = executor.execute_variable(
            date_proposal("int_month", "date_month"), before,
            column_types={"IntDate": "numeric"}, column_formats=formats)
        self.assertEqual([3, 12, None, None], month.result.after["int_month"])

    def test_a_column_that_is_not_a_date_stops_the_date_operation(self):
        before = {"IntDate": [days(2024, 3, 15)]}
        for formats, types in (({"IntDate": "%9.0g"}, {"IntDate": "numeric"}),
                               ({"IntDate": "%tC"}, {"IntDate": "numeric"}),
                               ({}, {"IntDate": "numeric"}),
                               ({"IntDate": "%td"}, {"IntDate": "string"})):
            with self.subTest(formats=formats, types=types):
                with self.assertRaisesRegex(executor.ProposalExecutionError,
                                            "IntDate is not a Stata daily date"):
                    executor.execute_variable(date_proposal(), before,
                                              column_types=types,
                                              column_formats=formats)

    def test_the_two_digit_rule_runs_and_counts_the_bad_codes(self):
        before = {"raw_value": [111.0, 9811.0, 1.5, 12345.0, NAN, 4510.0]}
        result = executor.execute_variable(
            pad_proposal(), before, column_types={"raw_value": "numeric"})
        self.assertEqual(["0100", "9800", None, None, None, "4500"],
                         result.result.after["industrycat_isic"])
        self.assertEqual(2, result.display["unmapped_rows"])
        self.assertNotIn("pad_direction", result.display)
        self.assertEqual("counts", result.display["summary"]["form"])

    def test_an_undecided_width_records_the_pad_direction_codes(self):
        before = {"raw_value": ["111", "0111", "1110", "111", "45"]}
        result = executor.execute_variable(
            pad_proposal(basis="undecided"), before,
            column_types={"raw_value": "string"})
        # 111 is division 11 as stored and division 01 padded; 45 is
        # division 45 as stored and 00 padded.
        self.assertEqual({"distinct_codes": 2, "cases": 3,
                          "codes": [{"code": "111", "cases": 2},
                                    {"code": "45", "cases": 1}]},
                         result.display["pad_direction"])

    def test_the_join_gives_the_padded_key(self):
        before = {"DiaryID": [12.0, 12.0, 345.0, NAN], "QuarterNo": [1.0, 2.0, 1.0, 1.0]}
        result = executor.execute_variable(
            join_proposal(), before,
            column_types={"DiaryID": "numeric", "QuarterNo": "numeric"})
        self.assertEqual(["00012-001", "00012-002", "00345-001", None],
                         result.result.after["hhid"])
        with self.assertRaisesRegex(executor.ProposalExecutionError, "wider"):
            executor.execute_variable(
                join_proposal(), {"DiaryID": [123456.0], "QuarterNo": [1.0]},
                column_types={"DiaryID": "numeric", "QuarterNo": "numeric"})

    def test_a_derivation_reads_the_approved_detailed_code(self):
        details = ["0111", "8510", "C", "0400", "", "9900"]
        result = executor.execute_variable(
            derived_proposal(), {"other": [1] * 6},
            approved_columns={"industrycat_isic": details})
        self.assertEqual([1, 10, 3, None, None, 10],
                         result.result.after["industrycat10"])
        self.assertEqual(1, result.display["unmapped_rows"])
        occup = executor.execute_variable(
            derived_proposal("occup", "isco_2008"), {"other": [1] * 3},
            approved_columns={"occup_isco": ["5112", "0110", "51"]})
        self.assertEqual([5, 10, None], occup.result.after["occup"])
        # The other direction: with no approved detailed column the
        # derivation stops. A declared dependency is never its input.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "approved industrycat_isic column is unavailable"):
            executor.execute_variable(derived_proposal(), {"other": [1] * 6})

    def test_the_fixed_line_clears_a_row_after_the_operation(self):
        # B2 plan, R11: the scope is everyone and the approved lstatus holds a
        # 2 in one row. The template line `replace industrycat_isic = "" if
        # lstatus != 1` clears that row after the operation.
        before = {"raw_value": [111.0, 4510.0, 9811.0]}
        result = executor.execute_variable(
            pad_proposal(), before, column_types={"raw_value": "numeric"},
            approved_columns={"lstatus": [1, 2, 1]})
        self.assertEqual(["0100", None, "9800"], result.result.after["industrycat_isic"])
        derived = executor.execute_variable(
            derived_proposal(), {"other": [1, 1, 1]},
            approved_columns={"industrycat_isic": ["0111", "8510", "4510"],
                              "lstatus": [1, 2, 1]})
        self.assertEqual([1, None, 6], derived.result.after["industrycat10"])

    def test_a_model_operation_validates_passes_the_gate_and_runs_to_a_checked_result(self):
        # The pass direction of the runnable gate (B2 plan, C21).
        proposal = date_proposal()
        before = {"IntDate": [days(2024, 3, 15), days(2024, 4, 2), NAN]}
        catalog.validate_proposal(proposal, available_columns=set(before))
        with tempfile.TemporaryDirectory() as folder:
            attempt = Path(folder) / "attempt"
            attempt.mkdir()
            (attempt / "proposal.json").write_text(json.dumps(proposal))
            self.assertIsNone(section_run._cannot_run(
                attempt, column_formats={"IntDate": "%td"}))
        result = executor.execute_variable(
            proposal, before, column_types={"IntDate": "numeric"},
            column_formats={"IntDate": "%td"}).result
        report = checks.check_result("int_year", before, result.after,
                                     proposal=proposal,
                                     context=context(3, column_formats={"IntDate": "%td"}))
        self.assertEqual("pass", mapping(report)["status"])
        self.assertNotEqual("fail", report["status"])
        self.assertNotEqual("blocked", report["status"])


class OperationCheckerTests(unittest.TestCase):
    """The operation on both paths of the checker.

    CHANGED (2026-10-02, lighter checks, verifier round 2): the checker does
    not replay the operation (the mapping replay) for the trusted in-process
    executor of the run. The approved plan of the lighter checks (owner:
    "Ok") removes that second computation; the Python-Stata parity tests and
    the executor tests prove the operations. On that path each test asserts
    the values of the executor, and that the checker mapping line passes.
    The executor refuses a date operation without the trusted formats and a
    derived operation without the approved column. An outside executor
    (context key outside_executor=True) keeps the replay, so each test also
    asserts the replay verdicts of 50e84e0 ("pass", "fail" and "blocked")
    on that path."""

    def check(self, variable, proposal, before, after, **extras):
        return checks.check_result(variable, before, after, proposal=proposal,
                                   context=context(len(next(iter(after.values()))),
                                                   **extras))

    def test_the_replay_passes_and_a_changed_row_fails(self):
        before = {"raw_value": [111.0, 9811.0, 1.5]}
        result = executor.execute_variable(
            pad_proposal(), before, column_types={"raw_value": "numeric"}).result
        self.assertEqual(["0100", "9800", None], list(result.after["industrycat_isic"]))
        found = mapping(self.check("industrycat_isic", pad_proposal(), before, result.after))
        self.assertEqual(("pass", "pad_two_digit"),
                         (found["status"], found["metrics"]["operation"]))
        self.assertEqual("pass", mapping(self.check(
            "industrycat_isic", pad_proposal(), before, result.after,
            outside_executor=True))["status"])
        wrong = {**result.after, "industrycat_isic": ["1100", "9800", None]}
        found = mapping(self.check("industrycat_isic", pad_proposal(), before, wrong,
                                   outside_executor=True))
        self.assertEqual(("fail", 1), (found["status"], found["metrics"]["affected_rows"]))

    def test_a_date_replay_needs_the_trusted_formats(self):
        before = {"IntDate": [days(2024, 3, 15)]}
        result = executor.execute_variable(
            date_proposal(), before, column_types={"IntDate": "numeric"},
            column_formats={"IntDate": "%td"}).result
        self.assertEqual([2024], list(result.after["int_year"]))
        self.assertEqual("pass", mapping(self.check(
            "int_year", date_proposal(), before, result.after,
            column_formats={"IntDate": "%td"}))["status"])
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "not a Stata daily date"):
            executor.execute_variable(date_proposal(), before,
                                      column_types={"IntDate": "numeric"})
        self.assertEqual("pass", mapping(self.check(
            "int_year", date_proposal(), before, result.after,
            column_formats={"IntDate": "%td"}, outside_executor=True))["status"])
        self.assertEqual("blocked", mapping(self.check(
            "int_year", date_proposal(), before, result.after,
            outside_executor=True))["status"])

    def test_a_derivation_replay_reads_only_a_trusted_approved_column(self):
        approved = {"industrycat_isic": ["0111", "8510", "4510"]}
        result = executor.execute_variable(
            derived_proposal(), {"other": [1, 1, 1]},
            approved_columns=approved).result
        self.assertEqual([1, 10, 6], list(result.after["industrycat10"]))
        before = {"other": [1, 1, 1]}
        self.assertEqual("pass", mapping(self.check(
            "industrycat10", derived_proposal(), before, result.after,
            approved_columns=["industrycat_isic"]))["status"])
        # The other direction: without the approved column the executor
        # refuses the operation, so no result reaches the checker.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "approved industrycat_isic column is unavailable"):
            executor.execute_variable(derived_proposal(), before)
        # The replay of an outside executor: with the approved column it
        # passes. The column is in the data, but without the name in the
        # trusted context the replay is blocked.
        self.assertEqual("pass", mapping(self.check(
            "industrycat10", derived_proposal(), before, result.after,
            approved_columns=["industrycat_isic"], outside_executor=True))["status"])
        self.assertEqual("blocked", mapping(self.check(
            "industrycat10", derived_proposal(), before, result.after,
            outside_executor=True))["status"])

    def test_the_replay_keeps_the_fixed_lines(self):
        # B2 plan, R11, both directions: the executor and the replay of an
        # outside executor clear the row of a person who is not employed,
        # and on the replay a result that keeps a value in that row fails.
        before = {"raw_value": [111.0, 4510.0, 9811.0]}
        approved = {"lstatus": [1, 2, 1]}
        result = executor.execute_variable(
            pad_proposal(), before, column_types={"raw_value": "numeric"},
            approved_columns=approved).result
        self.assertEqual(["0100", None, "9800"], list(result.after["industrycat_isic"]))
        good = self.check("industrycat_isic", pad_proposal(), before, result.after,
                          approved_columns=["lstatus"])
        self.assertEqual("pass", mapping(good)["status"])
        details = {"industrycat_isic": ["0111", "8510", "4510"], "lstatus": [1, 2, 1]}
        derived = executor.execute_variable(
            derived_proposal(), {"other": [1, 1, 1]}, approved_columns=details).result
        self.assertEqual([1, None, 6], list(derived.after["industrycat10"]))
        good = self.check("industrycat_isic", pad_proposal(), before, result.after,
                          approved_columns=["lstatus"], outside_executor=True)
        self.assertEqual("pass", mapping(good)["status"])
        kept = {**result.after, "industrycat_isic": ["0100", "4500", "9800"]}
        bad = self.check("industrycat_isic", pad_proposal(), before, kept,
                         approved_columns=["lstatus"], outside_executor=True)
        self.assertEqual("fail", mapping(bad)["status"])
        names = ["industrycat_isic", "lstatus"]
        self.assertEqual("pass", mapping(self.check(
            "industrycat10", derived_proposal(), {"other": [1, 1, 1]}, derived.after,
            approved_columns=names, outside_executor=True))["status"])
        left = {**derived.after, "industrycat10": [1, 10, 6]}
        self.assertEqual("fail", mapping(self.check(
            "industrycat10", derived_proposal(), {"other": [1, 1, 1]}, left,
            approved_columns=names, outside_executor=True))["status"])


class RunnableGateTests(unittest.TestCase):
    """The runnable gate of the B2 plan, section 1.4 (section_run._cannot_run)."""

    def attempt(self, proposal, origin=None):
        folder = Path(self.folder.name) / f"attempt-{len(list(Path(self.folder.name).iterdir()))}"
        folder.mkdir()
        (folder / "proposal.json").write_text(json.dumps(proposal))
        if origin is not None:
            (folder / "task.json").write_text(json.dumps({"origin": origin}))
        return folder

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def test_a_code_attempt_runs_its_code_only_operation(self):
        self.assertIsNone(section_run._cannot_run(
            self.attempt(join_proposal(), origin="code_built")))
        self.assertIsNone(section_run._cannot_run(
            self.attempt(derived_proposal(), origin="code_built")))

    def test_a_model_attempt_with_a_code_only_operation_cannot_run(self):
        strategy, sources, logic = section_run._cannot_run(
            self.attempt(join_proposal()))
        self.assertEqual("calculation_or_derivation", strategy)
        self.assertEqual("the operation concatenate_padded is built by code only", logic)
        self.assertEqual(["DiaryID", "QuarterNo"], [item["id"] for item in sources])
        # An unresolved code card from another origin is no code attempt.
        self.assertIsNotNone(section_run._cannot_run(
            self.attempt(join_proposal(), origin="fill_failed")))

    def test_a_date_operation_runs_only_on_a_stata_date(self):
        attempt = self.attempt(date_proposal())
        self.assertIsNone(section_run._cannot_run(
            attempt, column_formats={"IntDate": "%tdDD/NN/CCYY"}))
        for formats in ({"IntDate": "%tC"}, {"IntDate": "%9.0g"}, {}, None):
            with self.subTest(formats=formats):
                _strategy, _sources, logic = section_run._cannot_run(
                    attempt, column_formats=formats)
                self.assertEqual(
                    "IntDate is not a Stata daily date or datetime (%td or %tc)", logic)

    def test_a_model_operation_runs_and_a_calculation_still_cannot(self):
        self.assertIsNone(section_run._cannot_run(self.attempt(pad_proposal())))
        calculation = base("subnatid1")
        calculation["construction"] = {
            "strategy": "calculation_or_derivation",
            "expression": {"operator": "extract_year",
                           "arguments": [{"input": {"source_id": "raw_value"}}],
                           "parameters": []},
            "input_units": [{"input": {"source_id": "raw_value"},
                             "unit_or_format": "date"}],
            "evidence_refs": ["e1"], "explanation": "Invented calculation."}
        self.assertEqual(("calculation_or_derivation", [source()], None),
                         section_run._cannot_run(self.attempt(calculation)))

    def test_the_card_shows_the_reason_of_task_logic(self):
        task = {"origin": "cannot_run", "strategy": "calculation_or_derivation",
                "logic": "the operation concatenate_padded is built by code only"}
        self.assertEqual(("the operation concatenate_padded is built by code only",
                          False), review.unresolved_logic(join_proposal(), task))
        task.pop("logic")
        # CHANGED (2026-10-15, no plan labels): the line ended in "(build D)".
        # Owner, 2026-10-15: "Please make sure that nothing says (build D) or
        # somethign int he runs".
        self.assertEqual(("needs a calculation outside the closed operations (a later "
                          "version of the app)", False),
                         review.unresolved_logic(join_proposal(), task))


class StataFormTests(unittest.TestCase):
    """The rendered blocks of the operations (the Stata runs are in
    test_construction_stata_parity.py)."""

    def test_each_operation_renders_its_block(self):
        cases = (
            (date_proposal(), {"IntDate": "numeric"}, "year(IntDate)"),
            (date_proposal("int_month", "date_month"), {"IntDate": "numeric"},
             "month(dofc(IntDate))"),
            (pad_proposal(), {"raw_value": "numeric"}, '+ "00" if'),
            (join_proposal(), {"DiaryID": "numeric", "QuarterNo": "numeric"},
             'assert ustrlen('),
        )
        for proposal, types, expected in cases:
            with self.subTest(variable=proposal["variable"]):
                block = render(proposal, column_types=types)
                self.assertIn(expected, block)
                self.assertNotIn("Unresolved", block)

    def test_a_derived_block_reads_the_detailed_column(self):
        # CHANGED (2026-10-28, readable code): the derived operations get
        # the plain form now. The assertions of the compiled lines read
        # render_compiled, with the same text. The plain block gets the same
        # checks on its logical lines, where /// joins a folded line. Before,
        # the assertions read the render.
        from test_template_adapter import render_compiled  # noqa: PLC0415
        compiled = render_compiled(derived_proposal(), column_types={},
                                   available_columns=set())
        plain = render(derived_proposal(), column_types={}, available_columns=set())
        logical = plain.replace(" ///\n\t    ", " ")
        # Under ISIC Rev. 4 the divisions of P (85) and Q (86 to 88) and the
        # letters P and Q give 10.
        for block in (compiled, logical):
            tens = [line for line in block.splitlines() if " = 10 if " in line]
            self.assertTrue(any('"85", "86", "87", "88"' in line for line in tens))
            self.assertIn('inlist(industrycat_isic, "P", "Q", "R", "S", "T", "U")', block)
            self.assertIn("replace industrycat10 = . if lstatus != 1", block)
        self.assertIn("inlist(_division, ", logical)
        for form in (render_compiled, render):
            block = form(derived_proposal("occup", "isco_1988"), column_types={},
                         available_columns=set())
            self.assertIn('real(substr(occup_isco, 1, 1))', block)

    def test_a_date_block_on_a_text_column_is_refused(self):
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    "IntDate is not a Stata daily date"):
            render(date_proposal(), column_types={"IntDate": "string"})


class CodeBuiltRuleTests(unittest.TestCase):
    """The two rules of every code-built proposal (B2 plan, C4 and C17)."""

    def fixed_year(self):
        proposal = base("year")
        proposal["sources"] = []
        proposal["evidence"] = [code_built.code_evidence(
            "metadata", "the folder name TST_2024_LFS_V01_M")]
        proposal["domain"] = {}
        proposal["construction"] = {
            "strategy": "fixed_value_or_metadata", "value": 2024,
            "context_basis": "from the folder name TST_2024_LFS_V01_M",
            "evidence_refs": ["e1"], "explanation": "The survey start year."}
        return proposal

    def test_an_assembled_column_of_the_name_stays_as_src(self):
        # Decision B2-D24: the invented assembled column year keeps its
        # values under year_src, and the input_preservation check passes.
        before = {"year": [2023.0, 2023.0, NAN]}
        proposal = code_built.keep_assembled(self.fixed_year(), set(before))
        self.assertEqual([{"source_id": "year", "name": "year_src"}],
                         proposal["preserve_and_compare"]["preserved_names"])
        result = executor.execute_variable(proposal, before,
                                           column_types={"year": "numeric"}).result
        self.assertEqual([2024, 2024, 2024], result.after["year"])
        self.assertEqual(before["year"][:2], result.after["year_src"][:2])
        report = checks.check_result("year", before, result.after, proposal=proposal,
                                     context=context(3))
        preserved = next(item for item in report["findings"]
                         if item["check"] == "input_preservation")
        self.assertEqual("pass", preserved["status"])
        block = render(proposal, column_types={"year": "numeric"},
                       available_columns=set(before))
        self.assertIn("clonevar year_src = year", block)
        # The other direction: without the alias the executor refuses.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "existing year input"):
            executor.execute_variable(self.fixed_year(), before,
                                      column_types={"year": "numeric"})

    def test_a_src_column_that_exists_builds_nothing(self):
        self.assertIsNone(code_built.keep_assembled(self.fixed_year(),
                                                    {"year", "year_src"}))
        self.assertEqual(self.fixed_year(),
                         code_built.keep_assembled(self.fixed_year(), {"other"}))

    def test_the_evidence_has_no_quote(self):
        item = code_built.code_evidence("gld_rule", "contract_industrycat10.json")
        self.assertEqual({"id": "e1", "kind": "gld_rule",
                          "reference": "contract_industrycat10.json",
                          "page": None, "quote": None}, item)
        with self.assertRaises(code_built.CodeBuiltError):
            code_built.code_evidence("questionnaire", "Q1")


class CodeBuiltCardTests(unittest.TestCase):
    """A code attempt in a GEO run of the synthetic assembly (B2 plan, C12).

    The GEO run uses the scripted runner of the section run tests, so no
    model call and no network call happen."""

    def setUp(self):
        import test_section_run as run_tests  # noqa: PLC0415
        self.run_tests = run_tests
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def code_urban(self):
        import geo_fixtures as geo  # noqa: PLC0415
        payload = self.case.payload()
        proposal = code_built.proposal_frame(payload, "urban", section="GEO")
        model = geo.urban_recode()
        proposal["sources"] = model["sources"]
        proposal["evidence"] = [code_built.code_evidence(
            "metadata", "the invented settlement labels")]
        proposal["construction"] = model["construction"]
        return code_built.write_code_attempt(
            self.case.survey, payload, "urban", proposal, section="GEO",
            basis="from the invented value labels of Urban_Rural")

    def test_a_code_card_has_no_spawn_key_and_a_model_card_keeps_it(self):
        code, lines = self.case.front_door(self.run_tests.Script(), "yes", "a", None)
        self.assertEqual(2, code)
        # The model card of urban shows [s].
        # CHANGED (2026-10-26, set to missing): [m] follows [k], and the row
        # of five keys breaks before [c]. Owner, 2026-10-26: "a s k c and m
        # for missing".
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing\n[c] show the harmonization code",
                      "\n".join(lines))
        attempt = self.code_urban()
        task = json.loads((attempt / "task.json").read_text())
        self.assertEqual(("code_built", "from the invented value labels of Urban_Rural"),
                         (task["origin"], task["basis"]))
        # CHANGED (2026-10-27, the card agent marks): [s] on a card that code
        # computed opens the card talk, so the value or the rule of the
        # person wins over the result of code. The test asserted that the
        # code card has no [s], that "s" and "spawn" each print
        # CODE_BUILT_NO_SPAWN, and the key row "[a] approve   [k] skip ...".
        # It now asserts the key [s], one talk on the card and no such line.
        # The other direction, a code card with no talk that keeps the line,
        # is test_card_agent_marks.TheReviewKeyTests. Owner, 2026-10-26: "I'm
        # responsible for harmonization, not you."
        script = self.run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "Code mapped the two codes of Urban_Rural."
        code, lines = self.case.run_section(script, "s", "Which labels did code use?",
                                            "", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-02, card cuts): "computed by code" on its own line,
        # with no "proposal: proposed". Owner, 2026-10-02: "Yes to the four
        # options in screen report".
        self.assertRegex(text, r"(?m)^ {11}computed by code$")
        self.assertNotIn("proposal: proposed", text)
        # CHANGED (2026-10-26, screen layout and set to missing): the note
        # is a bullet with its tag in its column (the NOTES mockup), and [m]
        # follows [k]. It was "basis: from ..." and "[k] skip   [c] ...".
        self.assertIn("* basis   from the invented value labels of Urban_Rural", text)
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing\n[c] show the harmonization code", text)
        self.assertEqual(0, text.count(review.CODE_BUILT_NO_SPAWN))
        self.assertEqual(["urban"], [item["opening"]["card"]["variable"]
                                     for item in self.case.talks(script)])
        self.assertIn("Code mapped the two codes of Urban_Rural.", text)
        self.assertIn("urban approved", text)
        self.assertEqual("approved", review.outcome(attempt))
        self.assertEqual(attempt, self.case.current("urban"))
        self.assertFalse((attempt / review.RETRY_RECORD).exists())

    def test_a_cannot_run_card_shows_the_reason_of_task_json(self):
        # B2 plan, R3: code writes the reason of an operation that cannot
        # run in task.json logic, and the card shows it as its LOGIC line.
        code, _lines = self.case.front_door(self.run_tests.Script(), "yes", "a", None)
        self.assertEqual(2, code)
        logic = "the operation concatenate_padded is built by code only"
        attempt = section_run._unresolved_attempt(
            self.case.survey, self.case.payload(), "urban", section="GEO",
            origin="cannot_run", reason="The operation concatenate_padded is built "
            "by code only.", strategy="calculation_or_derivation", logic=logic)
        self.assertEqual(logic, json.loads((attempt / "task.json").read_text())["logic"])
        code, lines = self.case.run_section(None, "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("LOGIC      " + logic, text)
        self.assertNotIn("build D", text)
        self.assertEqual("unresolved", review.outcome(attempt))

    def test_a_code_proposal_that_does_not_validate_writes_nothing(self):
        code, _lines = self.case.front_door(self.run_tests.Script(), "yes", "a", None)
        self.assertEqual(2, code)
        before = self.case.current("urban")
        payload = self.case.payload()
        proposal = code_built.proposal_frame(payload, "urban", section="GEO")
        with self.assertRaises(code_built.CodeBuiltError):
            code_built.write_code_attempt(self.case.survey, payload, "urban",
                                          proposal, section="GEO", basis="x")
        proposal["status"] = "proposed"
        proposal["construction"] = {"strategy": "direct_copy",
                                    "source_id": "Absent", "conversion": "identity",
                                    "evidence_refs": ["e1"], "explanation": "x"}
        proposal["sources"] = [source("Absent")]
        proposal["evidence"] = [code_built.code_evidence("metadata", "x")]
        with self.assertRaises(Exception):
            code_built.write_code_attempt(self.case.survey, payload, "urban",
                                          proposal, section="GEO", basis="x")
        self.assertEqual(before, self.case.current("urban"))


class ReplayFormatTests(unittest.TestCase):
    """B2 plan, R4: the free replay of an approved proposal takes the trusted
    display formats, so an approved date operation gives its approved
    result_revision again and no result_changed card appears."""

    def replay(self, display_format):
        import approved_columns  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415
        before = {"IntDate": [days(2024, 3, 15), days(2023, 1, 2), NAN]}
        shared = {"columns": [{"variable": "IntDate", "storage_type": "double",
                               "display_format": display_format}]}
        with tempfile.TemporaryDirectory() as folder:
            attempt = Path(folder) / "variables" / "int_year" / "attempts" / "a1"
            attempt.mkdir(parents=True)
            (attempt / "proposal.json").write_text(json.dumps(date_proposal()))
            with mock.patch.object(approved_columns.questionnaire_extract,
                                   "_verified_find_inputs",
                                   return_value=(shared, {}, None, None)):
                return approved_columns.replay(
                    Path(folder), None, attempt, store=approved_columns.ApprovedColumns(),
                    section="SUR", column_loader=lambda: before), before

    def test_the_replay_of_a_date_operation_gives_the_same_revision(self):
        (values, revision), before = self.replay("%td")
        first = executor.execute_variable(
            date_proposal(), before, column_types={"IntDate": "numeric"},
            column_formats={"IntDate": "%td"}).result
        self.assertEqual(([2024, 2023, None], first.result_revision), (values, revision))

    def test_a_replay_on_a_column_that_is_no_date_stops(self):
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "IntDate is not a Stata daily date"):
            self.replay("%9.0g")


class PadDirectionRecordTests(unittest.TestCase):
    """B2 plan, C13: result.json keeps the pad-direction codes (codes and
    whole counts only) of a pad_two_digit result with an undecided width."""

    def display(self, basis):
        before = {"raw_value": ["111", "0111", "45"]}
        return executor.execute_variable(
            pad_proposal(basis=basis), before,
            column_types={"raw_value": "string"}).display

    def test_the_record_goes_into_the_diagnostics_and_validates(self):
        diagnostics = review._variable_diagnostics(self.display("undecided"))
        self.assertEqual({"distinct_codes": 2, "cases": 2,
                          "codes": [{"code": "111", "cases": 1},
                                    {"code": "45", "cases": 1}]},
                         diagnostics["pad_direction"])
        review._check_pad_direction(diagnostics, pad_proposal(basis="undecided"))
        decided = review._variable_diagnostics(self.display("documented"))
        self.assertNotIn("pad_direction", decided)

    def test_a_record_of_another_proposal_or_with_a_value_is_refused(self):
        diagnostics = review._variable_diagnostics(self.display("undecided"))
        with self.assertRaises(review.ProposalReviewError):
            review._check_pad_direction(diagnostics, pad_proposal(basis="documented"))
        changed = copy.deepcopy(diagnostics)
        changed["pad_direction"]["codes"][0]["code"] = "Alice"
        with self.assertRaises(review.ProposalReviewError):
            review._check_pad_direction(changed, pad_proposal(basis="undecided"))
        changed = copy.deepcopy(diagnostics)
        changed["pad_direction"]["codes"][0]["label"] = "x"
        with self.assertRaises(review.ProposalReviewError):
            review._check_pad_direction(changed, pad_proposal(basis="undecided"))


class LogicLineTests(unittest.TestCase):
    def test_each_operation_has_one_line(self):
        cases = (
            (date_proposal(), "year of IntDate (Stata date)"),
            (date_proposal("int_month", "date_month"), "month of IntDate (Stata date)"),
            # CHANGED (2026-10-01, B3, R1): the line starts with the name of
            # its operation, because two operations now pad a code. The spec:
            # "The rule line on the card names the operation". Owner: "Yes,
            # they should keep to 4 digits, if only the 0 is missing in the
            # beginning, and everything matches then lets keep it to four
            # digits."
            (pad_proposal(), "pad_two_digit: pad raw_value to 4 (documented: "
                             "column label), first two digits + 00"),
            (join_proposal(), 'join DiaryID (5), QuarterNo (3) with "-"'),
            (derived_proposal(), "industrycat10 from industrycat_isic (isic_4): "
                                 "division to section to GLD group"),
            (derived_proposal("occup", "isco_2008"),
             "occup from the first digit of occup_isco (isco_2008)"),
        )
        for proposal, line in cases:
            with self.subTest(variable=proposal["variable"]):
                self.assertEqual(line, review._operation_line(
                    proposal["construction"], proposal["variable"]))
        # A construction without an operation keeps its own lines.
        self.assertIsNone(review._operation_line(
            {"strategy": "direct_copy", "source_id": "x"}, "age"))


if __name__ == "__main__":
    unittest.main()
