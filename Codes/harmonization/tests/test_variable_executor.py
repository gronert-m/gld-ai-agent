"""The executor for any active variable (2026-09-30, GEO section run).

Every survey, column, label and value in here is invented. The tests run
the Python executor, the runtime adapter and the readable Stata form. The
Stata runs are in test_geo_stata_parity.py.
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_executor as executor  # noqa: E402
import proposal_runtime  # noqa: E402
import template_adapter  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import base, industry_original, source, unresolved  # noqa: E402
from test_template_adapter import output_schema, render  # noqa: E402

NAN = float("nan")
# A respondent value of a text column. It must never reach a display, a
# summary or an error message.
SECRET_TEXT = "SECRET_PLACE_58213"
SECRET_NUMBER = 7_430_019.5
TYPES = {"Region": "numeric", "Urban_Rural": "numeric",
         "Region_name": "string", "urban": "numeric"}
LABELS = (("1", "Alpha"), ("2", "Beta"), ("3", "Gamma"))


def profile(labels=LABELS, *, status="enumerated", column="Region",
            kind="numeric") -> dict:
    """An invented categorical profile of one column."""
    return {"columns": [{
        "variable": column, "kind": kind, "status": status,
        "values": [{"raw_value": code, "effective_value_label": label}
                   for code, label in labels],
    }]}


def columns() -> dict:
    """Invented GEO-like columns, in the form that the dataset read gives."""
    return {
        "Region": [1.0, 2.0, 3.0, 99.0, NAN],
        "Urban_Rural": [1.0, 2.0, 1.0, NAN, 2.0],
        "Region_name": ["Alpha", "", " ", "Beta", "Gamma"],
    }


def evidence(column):
    return [{"id": "e1", "kind": "profile", "reference": column,
             "page": None, "quote": None}]


def copy_proposal(variable="subnatid1", column="Region",
                  conversion="lossless_string") -> dict:
    proposal = base(variable)
    proposal["sources"] = [source(column)]
    proposal["evidence"] = evidence(column)
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": column,
        "conversion": conversion, "evidence_refs": ["e1"],
        "explanation": "Copy the invented column.",
    }
    return proposal


def retained_proposal(variable="urban") -> dict:
    proposal = base(variable)
    proposal["sources"] = [source(variable, "provided_classification")]
    proposal["evidence"] = evidence(variable)
    proposal["construction"] = {
        "strategy": "verified_gld_variable_retained", "source_id": variable,
        "alignment": {name: {"evidence_refs": ["e1"], "finding": "Aligned."}
                      for name in ("definition", "universe",
                                   "reference_period", "codes_and_units")},
        "evidence_refs": ["e1"],
        "explanation": "The invented data holds the GLD column.",
    }
    return proposal


def survey_domain() -> dict:
    return {
        "representative_level": "subnatid1",
        "representative_dimensions": ["subnatid1"],
        "design_evidence_refs": ["e1"],
        "component_source_ids": [],
        "identifiable_level_not_assumed_representative": True,
        "intersection": {"used": False, "supported_by_design": False,
                         "dimensions": [], "evidence_refs": []},
        "explanation": "Invented design note.",
    }


def fixed_proposal(value="LFS") -> dict:
    """An invented fixed value of survey.

    CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey,
    so the fixed value moves to the active string variable survey. Its
    domain is the empty object."""
    proposal = base("survey")
    proposal["sources"] = []
    proposal["evidence"] = [{"id": "e1", "kind": "survey_document",
                             "reference": "invented:design", "page": None,
                             "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": value,
        "context_basis": "The invented cover page names the survey type.",
        "evidence_refs": ["e1"], "explanation": "One value for every row.",
    }
    return proposal


def name_recode() -> dict:
    """A recode of the text column Region_name (invented names)."""
    proposal = base("subnatid1")
    proposal["sources"] = [source("Region_name")]
    proposal["evidence"] = evidence("Region_name")
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "Region_name",
        "mapping": [{"source_codes": ["Alpha"], "target": "1 - Alpha",
                     "evidence_refs": ["e1"]},
                    {"source_codes": ["Beta"], "target": "2 - Beta",
                     "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "Each invented name maps to its code.",
    }
    return proposal


def industry_recode(unmapped="preserve_nonmissing_source", codes=(1,),
                    target="0001") -> dict:
    """An invented industry_orig recode of the column raw_value.

    Added (2026-09-30, B1 run loop, R9)."""
    proposal = industry_original("industry_orig")
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "raw_value",
        "mapping": [{"source_codes": list(codes), "target": target,
                     "evidence_refs": ["e1"]}],
        "unmapped": unmapped, "evidence_refs": ["e1"],
        "explanation": "Pad the invented code 1 and keep the other codes.",
    }
    return proposal


def run(proposal, before=None, **options):
    options.setdefault("column_types", TYPES)
    return executor.execute_variable(
        proposal, columns() if before is None else before, **options)


class VariableExecutorTests(unittest.TestCase):
    def test_a_string_recode_gives_the_targets_and_counts_unmapped_rows(self):
        proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta"))
        result = run(proposal, categorical_profiles=profile())
        self.assertEqual(["1 - Alpha", "2 - Beta", None, None, None],
                         result.result.after["subnatid1"])
        # Code 3 has no row; code 99 is not declared missing, so it counts.
        self.assertEqual(2, result.display["unmapped_rows"])

    def test_a_recode_to_zero_and_one(self):
        result = run(geo.urban_recode())
        self.assertEqual([1, 0, 1, None, 0], result.result.after["urban"])
        self.assertEqual(0, result.display["unmapped_rows"])

    def test_a_lossless_string_copy_of_whole_codes(self):
        result = run(copy_proposal())
        self.assertEqual(["1", "2", "3", "99", None],
                         result.result.after["subnatid1"])

    def test_a_lossless_string_copy_refuses_a_fraction(self):
        before = columns()
        before["Region"] = [1.0, 2.5, 3.0, 4.0, NAN]
        with self.assertRaisesRegex(executor.ProposalExecutionError, "fraction"):
            run(copy_proposal(), before)

    def test_an_identity_copy_of_a_string_column(self):
        result = run(copy_proposal(column="Region_name", conversion="identity"))
        # Only "" is missing, as Stata's missing() reads a text.
        self.assertEqual(["Alpha", None, " ", "Beta", "Gamma"],
                         result.result.after["subnatid1"])

    def test_a_retained_gld_column_is_kept(self):
        before = columns()
        before["urban"] = [1.0, 0.0, NAN, 1.0, 0.0]
        result = run(retained_proposal(), before)
        self.assertEqual([1.0, 0.0, None, 1.0, 0.0],
                         result.result.after["urban"])
        self.assertEqual("verified_gld_variable_retained",
                         result.display["strategy"])

    def test_an_existing_target_needs_retention_or_an_alias(self):
        before = columns()
        before["urban"] = [1.0, 0.0, NAN, 1.0, 0.0]
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "existing urban input"):
            run(geo.urban_recode(), before)
        proposal = geo.urban_recode()
        proposal["preserve_and_compare"]["preserved_names"] = [
            {"source_id": "urban", "name": "urban_supplied"}]
        proposal["sources"].append(source("urban", "provided_classification"))
        result = run(proposal, before)
        self.assertEqual([1, 0, 1, None, 0], result.result.after["urban"])
        self.assertEqual(before["urban"], result.result.after["urban_supplied"])

    def test_a_fixed_value_fills_the_scope_only(self):
        proposal = fixed_proposal()
        proposal["sources"] = [source("Urban_Rural")]
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Urban_Rural"}, "operator": "eq", "value": 1}
        result = run(proposal)
        self.assertEqual(["LFS", None, "LFS", None, None],
                         result.result.after["survey"])
        self.assertEqual(3, result.display["out_of_scope_rows"])

    def test_an_unresolved_proposal_gives_missing_rows(self):
        result = run(unresolved("urban"))
        self.assertEqual([None] * 5, result.result.after["urban"])
        self.assertIsNone(result.display["strategy"])

    def test_an_unsupported_strategy_is_refused(self):
        proposal = base("subnatid1")
        proposal["sources"] = [source("Region")]
        proposal["evidence"] = evidence("Region")
        proposal["construction"] = {
            "strategy": "calculation_or_derivation",
            "expression": {"operator": "add", "arguments": [
                {"input": {"source_id": "Region"}}, {"literal": 1}],
                "parameters": []},
            "input_units": [{"input": {"source_id": "Region"},
                             "unit_or_format": "code"}],
            "evidence_refs": ["e1"], "explanation": "Invented.",
        }
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "Unsupported subnatid1 construction"):
            run(proposal)
        # The supported strategies run.
        self.assertTrue(run(geo.urban_recode()).result.after["urban"])

    def test_declared_missing_codes_stay_missing(self):
        proposal = copy_proposal()
        proposal["sources"][0]["missing_codes"] = [99]
        result = run(proposal)
        self.assertEqual(["1", "2", "3", None, None],
                         result.result.after["subnatid1"])
        recode = geo.subnatid1_recode()
        recode["sources"][0]["missing_codes"] = [99]
        result = run(recode)
        self.assertEqual(0, result.display["unmapped_rows"])

    def test_no_labor_age_gate_outside_lstatus(self):
        result = run(geo.urban_recode())
        self.assertNotIn("labor_age_gate", result.display)
        # CHANGED (2026-09-30, universe rule): the display also holds the
        # count of answered_anyway_rows. The owner approved the universe
        # rule for every card: "Yes thats good, that should apply for all".
        self.assertEqual(
            {"variable", "strategy", "total_rows", "summary",
             "out_of_scope_rows", "scope_unknown_rows", "unmapped_rows",
             "answered_anyway_rows", "result_revision"}, set(result.display))

    def test_lstatus_goes_to_the_lstatus_executor(self):
        import test_proposal_executor as lstatus_tests

        proposal = lstatus_tests.recode_proposal()
        before = {"provided_status": [1, 2, 3]}
        via_any = executor.execute_variable(proposal, before)
        direct = executor.execute_lstatus(proposal, before)
        self.assertEqual(direct.display, via_any.display)
        self.assertEqual(direct.result.result_revision,
                         via_any.result.result_revision)

    def test_the_codes_summary_counts_each_code_with_its_label(self):
        summary = run(geo.urban_recode()).display["summary"]
        self.assertEqual("codes", summary["form"])
        self.assertEqual(
            [(0, "Rural", 2), (1, "Urban", 2), (None, "Missing", 1)],
            [(item["code"], item["label"], item["rows"])
             for item in summary["distribution"]])
        self.assertEqual(0, summary["unexpected_rows"])
        # A copy of a code outside 0 and 1 counts as unexpected.
        copied = run(copy_proposal("urban", "Urban_Rural", "identity"))
        self.assertEqual(2, copied.display["summary"]["unexpected_rows"])

    def test_the_values_summary_needs_an_enumerated_recode_source(self):
        listed = run(geo.subnatid1_recode(), categorical_profiles=profile())
        summary = listed.display["summary"]
        self.assertEqual("values", summary["form"])
        self.assertEqual(
            [("1 - Alpha", 1), ("2 - Beta", 1), ("3 - Gamma", 1)],
            [(item["value"], item["rows"]) for item in summary["distribution"]])
        self.assertEqual(2, summary["missing_rows"])
        copied = run(copy_proposal(), categorical_profiles=profile())
        self.assertEqual("counts", copied.display["summary"]["form"])
        withheld = run(geo.subnatid1_recode(),
                       categorical_profiles=profile(status="withheld"))
        self.assertEqual("counts", withheld.display["summary"]["form"])
        self.assertEqual("counts", run(geo.subnatid1_recode())
                         .display["summary"]["form"])

    def test_the_values_summary_needs_the_documented_labels(self):
        held = run(geo.subnatid1_recode(("01 alpha", "Beta (2)", "3 GAMMA")),
                   categorical_profiles=profile())
        self.assertEqual("values", held.display["summary"]["form"])
        # A target without the label of its code gives the counts form.
        other = run(geo.subnatid1_recode(("1 - Alpha", "2 - Delta", "3 - Gamma")),
                    categorical_profiles=profile())
        self.assertEqual("counts", other.display["summary"]["form"])
        # A code with an empty label gives the counts form.
        empty = run(geo.subnatid1_recode(),
                    categorical_profiles=profile((("1", "Alpha"), ("2", ""),
                                                  ("3", "Gamma"))))
        self.assertEqual("counts", empty.display["summary"]["form"])

    def test_the_counts_summary_holds_no_value(self):
        # CHANGED (2026-10-02, short text table). Owner, 2026-10-02: "For
        # wave it should tabulate it not do this". A text result with at
        # most 12 values of at most 30 characters now keeps one count for
        # each value. The guard of this test stays for a text that can be
        # free text: the planted value now has 31 characters, one more than
        # the limit, and the summary still holds no value. The short case
        # is the next test.
        secret = SECRET_TEXT.ljust(executor.TEXT_TABLE_CHARS + 1, "Z")
        before = columns()
        before["Region_name"] = [secret, "", "Other", secret, "x"]
        result = run(copy_proposal(column="Region_name", conversion="identity"),
                     before)
        summary = result.display["summary"]
        self.assertEqual({"form": "counts", "total_rows": 5,
                          "distinct_values": 3, "missing_rows": 1}, summary)
        self.assertNotIn(SECRET_TEXT, json.dumps(result.display))

    def test_a_short_text_result_keeps_one_count_for_each_value(self):
        # Added (2026-10-02, short text table): 3 values of at most 30
        # characters give one count for each value.
        before = columns()
        before["Region_name"] = ["Q2", "", "Q1", "Q2", "Q3"]
        result = run(copy_proposal(column="Region_name", conversion="identity"),
                     before)
        self.assertEqual({"form": "counts", "total_rows": 5,
                          "distinct_values": 3, "missing_rows": 1,
                          "values": [{"value": "Q1", "rows": 1},
                                     {"value": "Q2", "rows": 2},
                                     {"value": "Q3", "rows": 1}]},
                         result.display["summary"])

    def test_the_revision_names_the_variable(self):
        values = ["1 - Alpha", None]
        self.assertNotEqual(executor._result_revision(values, "subnatid1"),
                            executor._result_revision(values, "subnatidsurvey"))
        # The lstatus stream keeps its old bytes.
        self.assertEqual(executor._result_revision([1, None]),
                         executor._result_revision([1, None], "lstatus"))
        result = run(geo.urban_recode())
        self.assertEqual(executor._result_revision([1, 0, 1, None, 0], "urban"),
                         result.result.result_revision)

    def test_the_runtime_adapter_passes_the_mapping_check(self):
        for proposal in (geo.urban_recode(), geo.subnatid1_recode(),
                         copy_proposal(), fixed_proposal()):
            with self.subTest(variable=proposal["variable"],
                              strategy=proposal["construction"]["strategy"]):
                checked = self.checked(proposal)
                findings = {item["check"]: item for item in checked.report["findings"]}
                self.assertEqual("pass", findings["mapping"]["status"])

    def checked(self, proposal, *, before=None, render_required=True):
        before = columns() if before is None else before
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=TYPES,
            categorical_profiles=profile())
        return proposal_runtime.run_submission(
            {"variable": proposal["variable"], "proposal": proposal},
            expected_variable=proposal["variable"],
            before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(proposal["variable"]),
            approved_dependencies={},
            questionnaire_documents={},
            checker_context={"actual_revision": copy.deepcopy(
                proposal["input_revision"])},
            executor=runtime_executor,
            column_types=TYPES,
            render_required=render_required,
        )

    def test_a_section_variable_renders_with_render_required(self):
        # A boolean source code for the text column cannot be written in
        # Stata, so the render refuses it before any number exists.
        # CHANGED (2026-11-15, the column types): the test used the number
        # code 1. Code now gives such a code the type of the text column
        # ("1"), so the render writes it. A boolean keeps its type, and the
        # refusal stays. Owner, 2026-11-15: "yes lets do the fix as well".
        proposal = name_recode()
        proposal["construction"]["mapping"][0]["source_codes"] = [True]
        with self.assertRaises(proposal_runtime.ProposalConstructionError):
            self.checked(proposal)
        # The same proposal with a text code renders and runs.
        self.assertEqual("pass", {item["check"]: item["status"] for item in
                                  self.checked(name_recode()).report["findings"]
                                  }["mapping"])

    def test_an_identity_copy_needs_the_target_kind(self):
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "needs a string source column"):
            run(copy_proposal(conversion="identity"))
        result = run(copy_proposal(column="Region_name", conversion="identity"))
        self.assertEqual("Alpha", result.result.after["subnatid1"][0])

    def test_a_retained_column_needs_its_own_name(self):
        before = columns()
        before["urban"] = [1.0, 0.0, NAN, 1.0, 0.0]
        proposal = retained_proposal()
        proposal["sources"].append(source("Urban_Rural"))
        proposal["construction"]["source_id"] = "Urban_Rural"
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "must be the column urban"):
            run(proposal, before)
        self.assertEqual(1.0, run(retained_proposal(), before)
                         .result.after["urban"][0])

    def test_a_whitespace_value_of_a_string_source_copies_as_stata_does(self):
        result = run(copy_proposal(column="Region_name"))
        self.assertEqual(" ", result.result.after["subnatid1"][2])
        self.assertIsNone(result.result.after["subnatid1"][1])
        summary = result.display["summary"]
        # " " is not missing in Stata, so it counts as a distinct value.
        self.assertEqual(1, summary["missing_rows"])
        self.assertEqual(4, summary["distinct_values"])

    def test_a_whole_number_from_2_53_is_refused_for_a_string_copy(self):
        before = columns()
        before["Region"] = [float(2 ** 53 - 1), 1.0, 2.0, 3.0, NAN]
        result = run(copy_proposal(), before)
        self.assertEqual(str(2 ** 53 - 1), result.result.after["subnatid1"][0])
        before["Region"] = [float(2 ** 53), 1.0, 2.0, 3.0, NAN]
        with self.assertRaisesRegex(executor.ProposalExecutionError, "too large"):
            run(copy_proposal(), before)

    def test_a_blank_text_code_of_a_recode_is_refused(self):
        proposal = name_recode()
        proposal["construction"]["mapping"][0]["source_codes"] = [" "]
        with self.assertRaisesRegex(executor.ProposalExecutionError, "blank text"):
            run(proposal)
        self.assertEqual(["1 - Alpha", None, None, "2 - Beta", None],
                         run(name_recode()).result.after["subnatid1"])

    def test_the_new_error_messages_hold_no_value(self):
        numbers = columns()
        numbers["Region"] = [SECRET_NUMBER, 1.0, 2.0, 3.0, NAN]
        big = columns()
        big["Region"] = [float(2 ** 60) + 4096.0, 1.0, 2.0, 3.0, NAN]
        texts = columns()
        texts["Region_name"] = [SECRET_TEXT, "", " ", "Beta", "Gamma"]
        cases = [
            (copy_proposal(), numbers),
            (copy_proposal(), big),
            (copy_proposal(conversion="identity"), numbers),
            (copy_proposal("urban", "Region_name", "lossless_numeric"), texts),
        ]
        for proposal, before in cases:
            with self.subTest(conversion=proposal["construction"]["conversion"]):
                with self.assertRaises(executor.ProposalExecutionError) as caught:
                    run(proposal, before)
                message = str(caught.exception)
                self.assertNotIn(SECRET_TEXT, message)
                self.assertNotIn(str(SECRET_NUMBER), message)
                self.assertNotIn("7430019", message)
                self.assertNotIn(str(int(2 ** 60)), message)

    def test_the_readable_block_is_used_only_when_safe(self):
        readable = [
            (geo.subnatid1_recode(), "replace subnatid1 = \"1 - Alpha\" if Region == 1"),
            (geo.urban_recode(), "replace urban = 0 if Urban_Rural == 2"),
            (copy_proposal(), 'strtrim(strofreal(Region, "%24.17g"))'),
            (copy_proposal(column="Region_name", conversion="identity"),
             "gen strL subnatid1 = Region_name if !missing(Region_name)"),
        ]
        for proposal, line in readable:
            with self.subTest(case=line):
                block = render(proposal, column_types=TYPES)
                self.assertIn(line, block)
                self.assertNotIn("tempvar", block)
        # CHANGED (2026-09-30, household fill): no active GEO variable has a
        # fixed value now. The readable fixed-value branch keeps its test on
        # survey, which the patch adds to the readable variables.
        with mock.patch.object(template_adapter, "_SECTION_READABLE",
                               template_adapter._SECTION_READABLE | {"survey"}):
            block = render(fixed_proposal(), column_types=TYPES)
        self.assertIn('gen strL survey = "LFS"', block)
        self.assertNotIn("tempvar", block)
        # CHANGED (2026-10-28, readable code): a block that the GEO form
        # refuses gets the plain form now. So the test switches the plain
        # form off (_Plain.lines gives None) to see the GEO form alone. The
        # test asserted the compiled form of the render before.
        no_plain = mock.patch.object(template_adapter._Plain, "lines",
                                     return_value=None)
        with no_plain:
            self.assertIn("tempvar", render(fixed_proposal(), column_types=TYPES))
        self.assertNotIn("tempvar", render(fixed_proposal(), column_types=TYPES))
        scoped = geo.urban_recode()
        scoped["scope"]["applies_if"] = {
            "input": {"source_id": "Urban_Rural"}, "operator": "ne", "value": 9}
        preserved = geo.urban_recode()
        preserved["sources"].append(source("urban", "provided_classification"))
        preserved["preserve_and_compare"]["preserved_names"] = [
            {"source_id": "urban", "name": "urban_supplied"}]
        missing_code = geo.urban_recode()
        missing_code["sources"][0]["missing_codes"] = [2]
        # CHANGED (2026-09-30, household fill): a fill is readable, unless an
        # assembled column has the name of a helper column of the fill.
        filled = geo.urban_recode()
        filled["sources"].append(source("hhid"))
        filled["construction"]["household_fill"] = {
            "key_source_ids": ["hhid"], "rule": "single_household_value"}
        block = render(filled, column_types=TYPES,
                       available_columns={"Urban_Rural", "hhid"})
        self.assertIn("bysort hhid (urban): replace urban = urban[1] if", block)
        self.assertIn("drop _hh_row _hh_first _hh_values", block)
        self.assertNotIn("tempvar", block)
        # (proposal, available columns, whether the block gets the plain form)
        compiled = [
            (scoped, None, True),
            (preserved, {"Urban_Rural", "urban"}, True),
            (missing_code, None, True),
            (retained_proposal(), {"urban"}, True),
            # CHANGED (2026-10-28, readable code): a household fill with a
            # helper name in the assembly gets the plain form now, and the
            # helper gets a number (_hh_row2). Before, it kept the compiled
            # form, and this line expected False.
            (filled, {"Urban_Rural", "hhid", "_hh_row"}, True),
        ]
        for proposal, available, plain in compiled:
            with self.subTest(compiled=proposal["construction"]["strategy"]):
                with no_plain:
                    block = render(proposal, column_types=TYPES,
                                   available_columns=available)
                self.assertIn("tempvar", block)
                block = render(proposal, column_types=TYPES,
                               available_columns=available)
                self.assertEqual(plain, "tempvar" not in block, block)
        block = render(filled, column_types=TYPES,
                       available_columns={"Urban_Rural", "hhid", "_hh_row"})
        self.assertIn("gen long _hh_row2 = _n", block)
        self.assertIn("drop _hh_row2 _hh_first _hh_values", block)

    def test_the_geo_form_never_answers_for_another_variable(self):
        for variable in ("lstatus", "male", "age"):
            fake = SimpleNamespace(proposal=geo.urban_recode(), variable=variable)
            self.assertIsNone(template_adapter._section_readable_lines(fake))


class IndustryRecodeTests(unittest.TestCase):
    """Added (2026-09-30, B1 run loop, R9): the industry_orig recode takes the
    unmapped rule of its output schema. Spec R9: "The industry_orig recode:
    the executor accepts the unmapped rule of its output schema"."""

    def test_the_rule_comes_from_one_function(self):
        self.assertEqual("preserve_nonmissing_source",
                         executor.schema_catalog.recode_unmapped_rule("industry_orig"))
        self.assertEqual("missing_and_flag",
                         executor.schema_catalog.recode_unmapped_rule("subnatid1"))
        schema = output_schema("industry_orig")
        recode = next(choice for choice in schema["properties"]["construction"]["oneOf"]
                      if choice.get("properties", {}).get("strategy", {}).get("const")
                      == "recode_or_standardize")
        self.assertEqual({"const": "preserve_nonmissing_source"},
                         recode["properties"]["unmapped"])

    def test_a_numeric_source_keeps_an_unmapped_code_as_text(self):
        before = {"raw_value": [1.0, 25.0, NAN, 1.0, 0.0]}
        result = run(industry_recode(), before, column_types={"raw_value": "numeric"})
        self.assertEqual(["0001", "25", None, "0001", "0"],
                         result.result.after["industry_orig"])
        self.assertEqual(0, result.display["unmapped_rows"])

    def test_the_checker_replay_passes_on_the_kept_codes(self):
        for before, types, proposal in (
                ({"raw_value": [1.0, 25.0, NAN, 1.0, 0.0]}, {"raw_value": "numeric"},
                 industry_recode()),
                ({"raw_value": ["A1", " ", "", "B22"]}, {"raw_value": "string"},
                 industry_recode(codes=("A1",), target="0101"))):
            with self.subTest(kind=types["raw_value"]):
                self.replay_passes(before, types, proposal)

    def test_the_executor_keeps_the_code_and_an_outside_replay_fails_when_it_is_lost(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the name
        # was test_the_checker_replay_fails_when_a_kept_code_is_lost. The
        # test asserts the executor and the replay of an outside executor
        # now, and the new name says both. The rename weakens no assertion.
        # The checker does not replay the recode (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes that second computation.
        # The executor keeps the unmapped code and maps the listed code, and
        # the Stata parity test proves the same rows, so the trusted path
        # asserts the executor: the kept code "B22" is not lost, and the
        # mapped code is not the source code. An outside executor (context
        # key outside_executor=True) keeps the replay, so the test also
        # asserts the replay verdicts of 50e84e0 on that path.
        before = {"raw_value": ["A1", " ", "", "B22"]}
        proposal = industry_recode(codes=("A1",), target="0101")
        result = run(proposal, before, column_types={"raw_value": "string"})
        values = result.result.after["industry_orig"]
        self.assertEqual(["0101", " ", None, "B22"], values)
        self.assertNotEqual(["0101", " ", None, None], values)
        self.assertNotEqual(["B22", " ", None, "B22"], values)
        context = {"expected_revision": proposal["input_revision"],
                   "actual_revision": proposal["input_revision"],
                   "row_ids_before": [0, 1, 2, 3], "row_ids_after": [0, 1, 2, 3],
                   "outside_executor": True}

        def mapping(values):
            report = executor.checker_layer.check_result(
                "industry_orig", before, {**before, "industry_orig": values},
                proposal=proposal, context=context)
            return next(item for item in report["findings"]
                        if item["check"] == "mapping")["status"]

        self.assertEqual("pass", mapping(["0101", " ", None, "B22"]))
        # A kept code that is lost fails, and so does a wrong mapped code.
        self.assertEqual("fail", mapping(["0101", " ", None, None]))
        self.assertEqual("fail", mapping(["B22", " ", None, "B22"]))
        # The replay reads a text of spaces as missing, so it cannot tell
        # the kept " " from a blank. The Stata parity test proves that row.
        self.assertEqual("pass", mapping(["0101", None, None, "B22"]))

    def replay_passes(self, before, types, proposal):
        checked = proposal_runtime.run_submission(
            {"variable": "industry_orig", "proposal": proposal},
            expected_variable="industry_orig", before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema("industry_orig"),
            approved_dependencies={}, questionnaire_documents={},
            checker_context={"actual_revision": copy.deepcopy(
                proposal["input_revision"])},
            executor=executor.VariableRuntimeExecutor(
                proposal, before, column_types=types),
            column_types=types, render_required=False,
        )
        findings = {item["check"]: item for item in checked.report["findings"]}
        self.assertEqual("pass", findings["mapping"]["status"])

    def test_a_string_source_keeps_an_unmapped_code_as_it_is(self):
        before = {"raw_value": ["A1", "B22", "", "A1"]}
        proposal = industry_recode(codes=("A1",), target="0101")
        result = run(proposal, before, column_types={"raw_value": "string"})
        self.assertEqual(["0101", "B22", None, "0101"],
                         result.result.after["industry_orig"])

    def test_a_text_of_spaces_is_kept_as_the_stata_copy_keeps_it(self):
        # The Stata block copies the source first, so a text of spaces is a
        # value of industry_orig. "" stays blank.
        before = {"raw_value": ["A1", " ", ""]}
        proposal = industry_recode(codes=("A1",), target="0101")
        result = run(proposal, before, column_types={"raw_value": "string"})
        self.assertEqual(["0101", " ", None], result.result.after["industry_orig"])
        # A recode that leaves an unmapped code missing still reads a text of
        # spaces as blank, as before.
        names = geo.subnatid1_recode()
        names["sources"] = [source("Region_name")]
        names["construction"]["source_id"] = "Region_name"
        names["construction"]["mapping"] = [
            {"source_codes": ["Beta"], "target": "2 - Beta", "evidence_refs": ["e1"]}]
        result = run(names)
        self.assertEqual([None, None, None, "2 - Beta", None],
                         result.result.after["subnatid1"])
        self.assertEqual(2, result.display["unmapped_rows"])

    def test_a_fraction_is_refused_and_not_kept(self):
        before = {"raw_value": [1.0, 2.5]}
        with self.assertRaisesRegex(executor.ProposalExecutionError, "fraction"):
            run(industry_recode(), before, column_types={"raw_value": "numeric"})

    def test_the_other_rule_is_refused_for_industry_orig(self):
        before = {"raw_value": [1.0, 25.0]}
        with self.assertRaises(executor.ProposalExecutionError):
            run(industry_recode("missing_and_flag"), before)
        # The executor guard refuses it too, after the schema check.
        with mock.patch.object(executor.schema_catalog, "validate_proposal"):
            with self.assertRaisesRegex(executor.ProposalExecutionError,
                                        "must keep an unmapped source code"):
                run(industry_recode("missing_and_flag"), before)

    def test_another_variable_with_the_industry_rule_still_fails(self):
        proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta"))
        proposal["construction"]["unmapped"] = "preserve_nonmissing_source"
        with self.assertRaises(executor.ProposalExecutionError):
            run(proposal, categorical_profiles=profile())
        with mock.patch.object(executor.schema_catalog, "validate_proposal"):
            with self.assertRaisesRegex(executor.ProposalExecutionError,
                                        "must leave an unmapped code missing"):
                run(proposal, categorical_profiles=profile())
        # The same recode with its own rule still runs.
        proposal["construction"]["unmapped"] = "missing_and_flag"
        result = run(proposal, categorical_profiles=profile())
        self.assertEqual(["1 - Alpha", "2 - Beta", None, None, None],
                         result.result.after["subnatid1"])


if __name__ == "__main__":
    unittest.main()
