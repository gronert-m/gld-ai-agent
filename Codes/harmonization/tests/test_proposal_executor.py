"""Focused tests for the restricted Python lstatus executor."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import random
import sys
import unittest
from unittest import mock

import numpy as np
import pandas as pd


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import proposal_executor as executor  # noqa: E402
import proposal_runtime  # noqa: E402
from test_schema_catalog import (  # noqa: E402
    lstatus_routing, questionnaire_logic, source,
)


def direct_proposal():
    proposal = lstatus_routing()
    proposal["status"] = "proposed"
    proposal["limitations"] = []
    proposal["sources"] = [source("provided_status", "provided_classification")]
    proposal["sources"][0]["missing_codes"] = ["99"]
    proposal["questions"] = []
    proposal["bindings"] = []
    proposal["construction"] = {
        "strategy": "direct_copy",
        "source_id": "provided_status",
        "conversion": "lossless_numeric",
        "evidence_refs": ["e1"],
        "explanation": "Use the documented provided status as the fallback.",
    }
    proposal["preserve_and_compare"] = {
        "provided_source_ids": [],
        "preserved_names": [],
        "comparison": "not_needed",
        "reason": "The provided status is the selected fallback.",
    }
    return proposal


def recode_proposal():
    proposal = direct_proposal()
    proposal["sources"][0]["missing_codes"] = []
    proposal["construction"] = {
        "strategy": "recode_or_standardize",
        "source_id": "provided_status",
        "mapping": [
            {"source_codes": [10], "target": 1, "evidence_refs": ["e1"]},
            {"source_codes": [20], "target": 2, "evidence_refs": ["e1"]},
            {"source_codes": [30], "target": 3, "evidence_refs": ["e1"]},
        ],
        "unmapped": "missing_and_flag",
        "evidence_refs": ["e1"],
        "explanation": "Map the documented supplied classification to GLD codes.",
    }
    proposal["preserve_and_compare"] = {
        "provided_source_ids": ["provided_status"],
        "preserved_names": [],
        "comparison": "not_possible",
        "reason": "The component questions are unavailable.",
    }
    return proposal


def retained_proposal():
    proposal = direct_proposal()
    proposal["sources"] = [source("lstatus", "provided_classification")]
    proposal["construction"] = {
        "strategy": "verified_gld_variable_retained",
        "source_id": "lstatus",
        "alignment": {
            name: {"evidence_refs": ["e1"], "finding": "Aligned."}
            for name in ("definition", "universe", "reference_period", "codes_and_units")
        },
        "evidence_refs": ["e1"],
        "explanation": "The existing GLD variable passed all alignment checks.",
    }
    return proposal


def full_routes_proposal():
    proposal = lstatus_routing()
    proposal["status"] = "proposed"
    proposal["limitations"] = []
    original = proposal["construction"]["routes"][0]

    def route(condition, value, explanation):
        item = copy.deepcopy(original)
        item["when"] = condition
        # D1: every lstatus route carries its questionnaire logic.
        item["questionnaire_when"] = questionnaire_logic(condition)
        item["assign"]["value"] = value
        item["explanation"] = explanation
        return item

    proposal["construction"]["routes"] = [
        route(
            {"input": {"question_id": "Q1"}, "operator": "eq", "value": 1},
            1,
            "Reported qualifying work.",
        ),
        route(
            {"input": {"question_id": "Q2"}, "operator": "eq", "value": 1},
            2,
            "No work and met the synthetic unemployment test.",
        ),
        route({"always": True}, 3, "All applicable tests were negative."),
    ]
    return proposal


def alternate_forms_proposal():
    """Two questionnaire forms whose routes must fall through cleanly."""
    proposal = full_routes_proposal()
    proposal["sources"].append(source("form"))
    proposal["questions"][0]["applies_if"] = {
        "input": {"source_id": "form"},
        "operator": "eq",
        "value": 1,
    }
    proposal["questions"][1]["applies_if"] = {
        "input": {"source_id": "form"},
        "operator": "eq",
        "value": 2,
    }
    evidence = proposal["construction"]["routes"][0]["evidence_refs"]
    q1_yes = {"input": {"question_id": "Q1"}, "operator": "eq", "value": 1}
    proposal["construction"]["routes"] = [
        {
            "when": q1_yes,
            "assign": {"variable": "lstatus", "value": 1},
            "evidence_refs": evidence,
            "explanation": "Form one records employment.",
        },
        {
            "when": {"not": copy.deepcopy(q1_yes)},
            "assign": {"variable": "lstatus", "value": 1},
            "evidence_refs": evidence,
            "explanation": "A negative form-one response is a synthetic route.",
        },
        {
            "when": {
                "input": {"question_id": "Q1"},
                "operator": "eq",
                "value": None,
            },
            "assign": {"variable": "lstatus", "value": 1},
            "evidence_refs": evidence,
            "explanation": "An applicable missing form-one response is explicit.",
        },
        {
            "when": {
                "input": {"question_id": "Q2"},
                "operator": "eq",
                "value": 1,
            },
            "assign": {"variable": "lstatus", "value": 2},
            "evidence_refs": evidence,
            "explanation": "Form two records unemployment.",
        },
        {
            "when": {"always": True},
            "assign": {"variable": "lstatus", "value": 3},
            "evidence_refs": evidence,
            "explanation": "All applicable questions were conclusively negative.",
        },
    ]
    # D1: every lstatus route carries its questionnaire logic.
    for item in proposal["construction"]["routes"]:
        item["questionnaire_when"] = questionnaire_logic(item["when"])
    return proposal


class LstatusExecutorTests(unittest.TestCase):
    def test_verified_existing_gld_variable_can_be_retained(self):
        proposal = retained_proposal()
        run = executor.execute_lstatus(proposal, {"lstatus": [1, 2, 3, None]})

        self.assertEqual(run.result.after["lstatus"], [1, 2, 3, None])
        self.assertEqual(
            run.display["strategy"], "verified_gld_variable_retained"
        )

    def test_direct_provided_fallback_normalizes_numeric_and_missing_values(self):
        proposal = direct_proposal()
        before = {"provided_status": ["1", "2", "99", None, "3"]}

        run = executor.execute_lstatus(proposal, before)

        self.assertIsInstance(run.result, proposal_runtime.ExecutionResult)
        self.assertEqual(run.result.after["lstatus"], [1, 2, None, None, 3])
        self.assertEqual(run.result.after["provided_status"], before["provided_status"])
        self.assertEqual(
            [item["count"] for item in run.display["categories"][:4]],
            [1, 1, 1, 2],
        )
        self.assertRegex(run.result.result_revision, r"^[0-9a-f]{64}$")
        self.assertEqual(run.display["result_revision"], run.result.result_revision)

    def test_recode_reports_unmapped_values_and_keeps_them_missing(self):
        proposal = recode_proposal()
        run = executor.execute_lstatus(
            proposal, {"provided_status": [10, 20, 30, 40, None]}
        )

        self.assertEqual(run.result.after["lstatus"], [1, 2, 3, None, None])
        self.assertEqual(run.display["unmapped_rows"], 1)
        self.assertEqual(run.display["categories"][3]["count"], 2)

    def test_a_blank_or_unmapped_answer_lets_the_later_route_fire(self):
        proposal = full_routes_proposal()
        before = {
            "q1": [1, 2, 2, None, 99, 1],
            "q2": [2, 1, 2, 1, 1, None],
        }

        run = executor.execute_lstatus(proposal, before)

        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so a blank q1 (row 4)
        # makes route 1 false, and the stored code 99 outside the code map
        # (row 5) reads as blank. Route 2 then gives both rows 2. Before, both
        # rows stopped at route 1 as unknown.
        self.assertEqual(run.result.after["lstatus"], [1, 2, 3, 2, 2, 1])
        self.assertEqual(
            [item["count"] for item in run.display["route_counts"]], [2, 3, 1]
        )
        self.assertEqual(run.display["unresolved_route_rows"], 0)
        self.assertEqual(run.display["no_true_route_rows"], 0)

    def test_question_bindings_translate_stored_codes_before_routing(self):
        proposal = full_routes_proposal()
        for binding in proposal["bindings"]:
            for link in binding["code_map"]:
                link["stored_codes"] = [
                    "Y" if link["question_code"] == 1 else "N"
                ]

        run = executor.execute_lstatus(
            proposal, {"q1": ["Y", "N", "N"], "q2": ["N", "Y", "N"]}
        )

        self.assertEqual(run.result.after["lstatus"], [1, 2, 3])

    def test_not_applicable_question_is_not_treated_as_a_missing_answer(self):
        proposal = full_routes_proposal()
        question = proposal["questions"][1]
        question.update(response_type="numeric", options=[])
        question["applies_if"] = {
            "input": {"source_id": "q1"},
            "operator": "eq",
            "value": 1,
        }
        binding = proposal["bindings"][1]
        binding["code_map"] = []
        evidence = proposal["construction"]["routes"][0]["evidence_refs"]
        proposal["construction"]["routes"] = [
            {
                "when": {
                    "input": {"question_id": "Q2"},
                    "operator": "eq",
                    "value": None,
                },
                "assign": {"variable": "lstatus", "value": 2},
                "evidence_refs": evidence,
                "explanation": "A missing applicable response needs review.",
            },
            {
                "when": {"always": True},
                "assign": {"variable": "lstatus", "value": 3},
                "evidence_refs": evidence,
                "explanation": "All applicable routes were negative.",
            },
        ]
        # D1: every lstatus route carries its questionnaire logic.
        for item in proposal["construction"]["routes"]:
            item["questionnaire_when"] = questionnaire_logic(item["when"])

        run = executor.execute_lstatus(proposal, {"q1": [2], "q2": [None]})

        self.assertEqual(run.result.after["lstatus"], [3])
        self.assertEqual(run.display["unresolved_route_rows"], 0)

    def test_inapplicable_first_form_falls_through_to_second_form(self):
        proposal = alternate_forms_proposal()

        run = executor.execute_lstatus(
            proposal,
            {
                "form": [2, 2, 2],
                "q1": [None, None, None],
                "q2": [1, 2, None],
            },
        )

        # Form-one comparisons, their negation, and a null comparison are all
        # inapplicable. They neither classify the row nor block form two.
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so the blank q2 of row 3
        # makes route 4 false, and the always route gives 3. Before, route 4
        # was unknown and the row stayed missing.
        self.assertEqual(run.result.after["lstatus"], [2, 3, 3])
        self.assertEqual(
            [item["count"] for item in run.display["route_counts"]],
            [0, 0, 0, 1, 2],
        )
        self.assertEqual(run.display["unresolved_route_rows"], 0)

    def test_every_admitted_direct_copy_conversion_executes_and_renders(self):
        cases = {
            # CHANGED (2026-10-28, readable code): the new execution writes
            # the plain form. An identity copy of a trusted number column
            # has no confirm line there, because gen stops on a text column
            # too. The test asserted the confirm line of the compiled form.
            "identity": {
                "before": {"provided_status": [1, 2, 3]},
                "column_type": "numeric",
                "rendered": "gen double lstatus = provided_status if "
                            "!missing(provided_status)",
            },
            "lossless_numeric": {
                "before": {"provided_status": ["1", "2", "3"]},
                "column_type": "string",
                "rendered": "assert !missing(real(provided_status))",
            },
        }
        for conversion, case in cases.items():
            with self.subTest(conversion=conversion):
                proposal = direct_proposal()
                proposal["construction"]["conversion"] = conversion
                proposal["sources"][0]["missing_codes"] = []
                prepared = proposal_runtime.prepare_submission(
                    {"variable": "lstatus", "proposal": proposal},
                    expected_variable="lstatus",
                    available_columns={"provided_status"},
                    expected_survey_id=proposal["survey_id"],
                    expected_row_unit="person",
                    expected_input_revision=proposal["input_revision"],
                    expected_shared_payload_sha256=(
                        proposal["shared_payload_sha256"]
                    ),
                    proposal_schema=(
                        proposal_runtime.proposal_transport.load_output_schema(
                            "lstatus"
                        )
                    ),
                    approved_dependencies={},
                    questionnaire_documents={},
                    column_types={"provided_status": case["column_type"]},
                )
                run = executor.execute_lstatus(proposal, case["before"])

                self.assertIn(case["rendered"], prepared.rendered_block)
                self.assertEqual(run.result.after["lstatus"], [1, 2, 3])

    def test_scope_false_and_scope_unknown_both_stay_missing(self):
        proposal = recode_proposal()
        proposal["sources"].append(source("eligible"))
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "eligible"},
            "operator": "eq",
            "value": 1,
        }
        run = executor.execute_lstatus(
            proposal,
            {"provided_status": [10, 20, 30], "eligible": [1, 0, None]},
        )

        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so a blank eligible makes
        # the scope false: the row is out of scope, not scope-unknown.
        self.assertEqual(run.result.after["lstatus"], [1, None, None])
        self.assertEqual(run.display["out_of_scope_rows"], 2)
        self.assertEqual(run.display["scope_unknown_rows"], 0)

        # An unresolved scope condition still leaves the scope unknown.
        proposal["scope"]["applies_if"] = {"any": [
            {"input": {"source_id": "eligible"}, "operator": "eq", "value": 1},
            {"unresolved": True, "reason": "The universe rule is not printed."},
        ]}
        run = executor.execute_lstatus(
            proposal,
            {"provided_status": [10, 20, 30], "eligible": [1, 0, None]},
        )
        self.assertEqual(run.result.after["lstatus"], [1, None, None])
        self.assertEqual(run.display["out_of_scope_rows"], 0)
        self.assertEqual(run.display["scope_unknown_rows"], 2)

    def test_revision_pinned_dependency_can_define_the_labor_age_scope(self):
        proposal = full_routes_proposal()
        proposal["dependencies"] = ["age"]
        proposal["dependency_revisions"] = {"age": "d" * 64}
        proposal["scope"]["applies_if"] = {
            "input": {"gld_variable": "age"},
            "operator": "ge",
            "value": 15,
        }

        run = executor.execute_lstatus(
            proposal,
            {"q1": [1, 1, 1], "q2": [1, 1, 1]},
            dependency_columns={"age": [30, 10, None]},
            dependency_revisions={"age": "d" * 64},
        )

        self.assertEqual(run.result.after["lstatus"], [1, None, None])
        self.assertEqual(run.result.after["age"], [30, 10, None])
        self.assertEqual(run.result.dependency_revisions, {"age": "d" * 64})
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so a blank age makes
        # "age ge 15" false: the row is out of scope, not scope-unknown.
        self.assertEqual(run.display["out_of_scope_rows"], 2)
        self.assertEqual(run.display["scope_unknown_rows"], 0)

    def test_existing_provided_lstatus_is_preserved_under_its_approved_alias(self):
        proposal = lstatus_routing()
        proposal["sources"].append(source("lstatus", "provided_classification"))
        proposal["preserve_and_compare"] = {
            "provided_source_ids": ["lstatus"],
            "preserved_names": [
                {"source_id": "lstatus", "name": "lstatus_provided"}
            ],
            "comparison": "requested",
            "reason": "Compare the reconstructed and supplied classifications.",
        }
        before = {"q1": [1, 2], "q2": [1, 2], "lstatus": [3, 2]}
        original = copy.deepcopy(before)

        run = executor.execute_lstatus(proposal, before)

        self.assertEqual(before, original)
        self.assertEqual(run.result.after["q1"], original["q1"])
        self.assertEqual(run.result.after["q2"], original["q2"])
        self.assertEqual(run.result.after["lstatus_provided"], [3, 2])
        self.assertEqual(run.result.after["lstatus"], [1, None])

    def test_trusted_views_share_unchanged_columns_and_allocate_outputs(self):
        proposal = lstatus_routing()
        proposal["sources"].append(source("provided_status", "provided_classification"))
        proposal["preserve_and_compare"] = {
            "provided_source_ids": ["provided_status"],
            "preserved_names": [{
                "source_id": "provided_status",
                "name": "lstatus_provided",
            }],
            "comparison": "requested",
            "reason": "Retain the supplied classification for comparison.",
        }
        q1 = (1, 2)
        q2 = (1, 2)
        supplied = (3, 2)
        before = {"q1": q1, "q2": q2, "provided_status": supplied}

        run = executor.execute_lstatus(proposal, before, copy_inputs=False)

        self.assertIs(q1, run.result.after["q1"])
        self.assertIs(q2, run.result.after["q2"])
        self.assertIs(supplied, run.result.after["provided_status"])
        self.assertIsNot(supplied, run.result.after["lstatus_provided"])
        self.assertIsInstance(run.result.after["lstatus"], list)

    def test_existing_target_cannot_be_overwritten_without_preservation(self):
        proposal = lstatus_routing()
        with self.assertRaisesRegex(
            executor.ProposalExecutionError, "must be preserved"
        ):
            executor.execute_lstatus(
                proposal, {"q1": [1], "q2": [1], "lstatus": [3]}
            )

    def test_a_listed_comparator_is_never_an_implicit_fallback(self):
        proposal = lstatus_routing()
        proposal["sources"].append(
            source("provided_status", "provided_classification")
        )
        proposal["preserve_and_compare"] = {
            "provided_source_ids": ["provided_status"],
            "preserved_names": [],
            "comparison": "requested",
            "reason": "Compare only; do not use this column as an unstated fallback.",
        }

        run = executor.execute_lstatus(
            proposal, {"q1": [None], "q2": [None], "provided_status": [1]}
        )

        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so blank answers make the
        # only route false. The row reaches no true route. The comparator is
        # still no fallback, so the result stays missing.
        self.assertEqual(run.result.after["lstatus"], [None])
        self.assertEqual(run.display["no_true_route_rows"], 1)
        self.assertEqual(run.display["unresolved_route_rows"], 0)

    def test_result_fingerprint_is_stable_and_changes_with_the_result(self):
        proposal = direct_proposal()
        first = executor.execute_lstatus(proposal, {"provided_status": ["1", "2"]})
        second = executor.execute_lstatus(proposal, {"provided_status": [1, 2]})
        changed = executor.execute_lstatus(proposal, {"provided_status": [1, 3]})

        self.assertEqual(first.result.result_revision, second.result.result_revision)
        self.assertNotEqual(first.result.result_revision, changed.result.result_revision)

    def test_result_fingerprint_stream_matches_the_original_canonical_document(self):
        values = [1, None, 2, 3, 1.5, "source"]
        expected = hashlib.sha256(json.dumps(
            {"variable": "lstatus", "values": values},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        original_dumps = executor.json.dumps

        def scalar_only(value, *args, **kwargs):
            if isinstance(value, (dict, list)):
                raise AssertionError("the streaming hash built a respondent-sized object")
            return original_dumps(value, *args, **kwargs)

        with mock.patch.object(executor.json, "dumps", side_effect=scalar_only):
            actual = executor._result_revision(values)

        self.assertEqual(expected, actual)

    def test_labor_age_rule_uses_only_revision_pinned_dependencies(self):
        proposal = full_routes_proposal()
        proposal["dependencies"] = ["age", "minlaborage"]
        proposal["dependency_revisions"] = {
            "age": "d" * 64,
            "minlaborage": "e" * 64,
        }
        # Reference both approved outputs in an unreachable trailing route so
        # the proposal contract and dependency declaration stay consistent.
        marker = copy.deepcopy(proposal["construction"]["routes"][0])
        marker["when"] = {
            "left": {"gld_variable": "age"},
            "operator": "ge",
            "right": {"gld_variable": "minlaborage"},
        }
        marker["assign"]["value"] = 3
        proposal["construction"]["routes"].append(marker)

        run = executor.execute_lstatus(
            proposal,
            {"q1": [1, 1], "q2": [2, 2]},
            dependency_columns={"age": [14, 30], "minlaborage": [15, 15]},
            dependency_revisions={"age": "d" * 64, "minlaborage": "e" * 64},
        )

        self.assertEqual([None, 1], run.result.after["lstatus"])
        self.assertEqual(
            {"status": "applied", "rows_set_missing": 1},
            run.display["labor_age_gate"],
        )

        no_dependencies = full_routes_proposal()
        pending = executor.execute_lstatus(
            no_dependencies,
            {
                "q1": [1],
                "q2": [2],
                # Same-named raw columns are not approved GLD dependencies.
                "age": [14],
                "minlaborage": [15],
            },
        )
        self.assertEqual([1], pending.result.after["lstatus"])
        self.assertEqual(
            {"status": "pending_dependencies", "rows_set_missing": 0},
            pending.display["labor_age_gate"],
        )

    def test_runtime_adapter_exposes_display_without_executing_rendered_text(self):
        proposal = direct_proposal()
        runtime_executor = executor.LstatusRuntimeExecutor(
            proposal, {"provided_status": [1, 2, 3]}
        )

        result = runtime_executor("this text is deliberately not executable")

        self.assertIsInstance(result, proposal_runtime.ExecutionResult)
        self.assertEqual(result.after["lstatus"], [1, 2, 3])
        self.assertIsNotNone(runtime_executor.last_execution)
        self.assertEqual(runtime_executor.last_execution.display["total_rows"], 3)

    def test_runtime_adapter_connects_to_existing_checker_boundary(self):
        proposal = full_routes_proposal()
        before = {"q1": [1, 2, 2], "q2": [2, 1, 2]}
        runtime_executor = executor.LstatusRuntimeExecutor(proposal, before)

        checked = proposal_runtime.run_submission(
            {"variable": "lstatus", "proposal": proposal},
            expected_variable="lstatus",
            before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=proposal_runtime.proposal_transport.load_output_schema(
                "lstatus"
            ),
            approved_dependencies={},
            questionnaire_documents={"synthetic-form": 1},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_ids_before": [0, 1, 2],
                "row_ids_after": [0, 1, 2],
            },
            executor=runtime_executor,
            column_types={"q1": "numeric", "q2": "numeric"},
        )

        self.assertEqual(checked.execution.after["lstatus"], [1, 2, 3])
        findings = {item["check"]: item for item in checked.report["findings"]}
        self.assertEqual(findings["mapping"]["status"], "pass")
        self.assertEqual(runtime_executor.last_execution.display["total_rows"], 3)

    def test_executor_rejects_wrong_variable_and_inconsistent_columns(self):
        with self.assertRaisesRegex(
            executor.ProposalExecutionError, "accepts only lstatus"
        ):
            executor.execute_lstatus({"variable": "age"}, {"age": [20]})

        proposal = recode_proposal()
        proposal["sources"].append(source("other"))
        with self.assertRaisesRegex(
            executor.ProposalExecutionError, "different row counts"
        ):
            executor.execute_lstatus(
                proposal, {"provided_status": [10, 20], "other": [1]}
            )

    def test_invalid_proposal_never_reaches_execution(self):
        proposal = direct_proposal()
        proposal["construction"]["conversion"] = "run_arbitrary_python"
        with self.assertRaisesRegex(
            executor.ProposalExecutionError, "failed local validation"
        ):
            executor.execute_lstatus(proposal, {"provided_status": [1]})


def former_result_revision(values, variable="lstatus"):
    """Return the digest that _result_revision gave before the chunked version.

    This is a copy of the former function. It calls _json_scalar and
    json.dumps once for each value. The tests use it as the reference.
    """
    digest = hashlib.sha256()
    digest.update(b'{"values":[')
    for index, value in enumerate(values):
        if index:
            digest.update(b",")
        encoded = json.dumps(
            executor._json_scalar(value, variable),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        digest.update(encoded)
    digest.update(b'],"variable":' + json.dumps(variable).encode("utf-8") + b'}')
    return digest.hexdigest()


def revision_outcome(function, values, variable="age"):
    """Return the digest, or the error type and text that the call raises.

    The test records any kind of error, because both functions must raise
    the same kind of error with the same text.
    """
    try:
        return function(values, variable)
    except Exception as error:
        return (type(error).__name__, str(error))


# INVENTED strings. The set holds a blank, a text of spaces, two names and
# one Georgian letter.
TEXT_OPTIONS = ["a", "", "  ", "Tbilisi", "Kutaisi", "ქ"]


def revision_cases(rows):
    """Return the cases of the digest comparison.

    Each case is a tuple of the label, the values, the set of the value
    types, and a flag that says whether both functions raise an error.

    The first nine cases come from the speed investigation. The tenth case
    holds plain str values. The string case of the investigation did not
    reach the plain str path, because numpy returns numpy.str_ objects and
    the fast path accepts only an exact str. Each dataset is INVENTED.
    """
    rng = np.random.default_rng(5)  # INVENTED seed
    mixed = [None, pd.NA, np.int64(3), np.float64(2.5), np.float64("nan"),
             True, False, 7, 7.0, 2 ** 60 + 1, "x", -0.0]
    return [
        ("python ints",
         [int(x) for x in rng.integers(0, 99, rows)],
         {int}, False),
        ("python floats with nan",
         [float(x) if x < 90 else float("nan")
          for x in rng.integers(0, 99, rows)],
         {float}, False),
        ("non-integer floats",
         [float(x) for x in rng.uniform(0, 1e6, rows)],
         {float}, False),
        ("strings as numpy.str_",
         list(rng.choice(TEXT_OPTIONS, size=rows)),
         {np.str_}, False),
        ("strings as plain str",
         random.Random(5).choices(TEXT_OPTIONS, k=rows),
         {str}, False),
        ("mixed with None, pd.NA, numpy scalars and bools",
         [mixed[i % len(mixed)] for i in range(rows)],
         {type(None), type(pd.NA), np.int64, np.float64, bool, int, float, str},
         False),
        ("numpy bool, an error in both",
         [1.0, np.bool_(True)],
         {float, np.bool_}, True),
        ("list from a pandas float column",
         pd.Series(rng.choice([1.0, 2.0, 3.0, np.nan], rows)).tolist(),
         {float}, False),
        ("pandas Series of float64, not a list",
         pd.Series(rng.choice([1.0, 2.0, np.nan], rows)),
         {float}, False),
        ("empty", [], set(), False),
    ]


class ResultRevisionTests(unittest.TestCase):
    """The chunked _result_revision gives the digest of the former function.

    Each dataset, name and number in this class is INVENTED.
    """

    # INVENTED size: four full chunks and a rest, at the chunk size of 65,536.
    ROWS = 300_000

    @classmethod
    def setUpClass(cls):
        cls.cases = revision_cases(cls.ROWS)

    def test_each_case_holds_the_value_types_that_it_claims(self):
        for label, values, types, _raises in self.cases:
            with self.subTest(case=label):
                self.assertEqual(types, {type(value) for value in values})

    def test_the_digest_matches_the_former_function_on_each_case(self):
        for label, values, _types, raises in self.cases:
            with self.subTest(case=label):
                former = revision_outcome(former_result_revision, values)
                current = revision_outcome(executor._result_revision, values)
                self.assertEqual(former, current)
                if raises:
                    self.assertIsInstance(former, tuple)
                else:
                    self.assertRegex(former, r"^[0-9a-f]{64}$")

    def test_the_same_errors_come_from_both_functions(self):
        bad_inputs = {
            "positive infinity": [1.0, float("inf")],
            "negative infinity as a numpy float": [np.float64("-inf")],
            "numpy bool": [1.0, np.bool_(True)],
            "a list is not a scalar": [1, [2]],
            "an int too large for a float": [1, 10 ** 400],
        }
        for label, values in bad_inputs.items():
            with self.subTest(case=label):
                former = revision_outcome(former_result_revision, values)
                current = revision_outcome(executor._result_revision, values)
                self.assertIsInstance(former, tuple)
                self.assertEqual(former, current)

    # INVENTED values. A value of the fast path sits next to a value of the
    # slow path, so each chunk edge falls between mixed values.
    EDGE_PATTERN = [1, None, 2.0, 2.5, "x", "", float("nan"), True,
                    np.int64(4), "ქ", 0.0, 7]

    def edge_rows(self, count):
        pattern = self.EDGE_PATTERN
        return [pattern[i % len(pattern)] for i in range(count)]

    def test_small_chunks_give_the_digest_of_the_former_function(self):
        for size in (1, 2, 3, 5):
            counts = sorted({0, 1, size - 1, size, size + 1, 2 * size,
                             2 * size + 1, 4 * size + 3})
            with mock.patch.object(executor, "_REVISION_CHUNK", size):
                for count in counts:
                    with self.subTest(chunk=size, rows=count):
                        self.assertEqual(
                            former_result_revision(self.edge_rows(count), "age"),
                            executor._result_revision(self.edge_rows(count), "age"),
                        )

    def test_the_real_chunk_size_gives_the_digest_at_its_edges(self):
        chunk = executor._REVISION_CHUNK
        for count in (chunk - 1, chunk, chunk + 1, 2 * chunk):
            with self.subTest(chunk=chunk, rows=count):
                self.assertEqual(
                    former_result_revision(self.edge_rows(count), "age"),
                    executor._result_revision(self.edge_rows(count), "age"),
                )

    def test_a_change_in_any_chunk_changes_the_digest(self):
        chunk = executor._REVISION_CHUNK
        values = [i % 5 for i in range(2 * chunk + 10)]  # INVENTED
        base = executor._result_revision(values, "age")
        for position in (0, chunk - 1, chunk, 2 * chunk, 2 * chunk + 9):
            changed = list(values)
            changed[position] += 1
            with self.subTest(position=position):
                self.assertNotEqual(
                    base, executor._result_revision(changed, "age"))
        self.assertNotEqual(base, executor._result_revision(values[:-1], "age"))
        self.assertNotEqual(base, executor._result_revision(values, "other"))

    def test_the_encoder_never_gets_more_than_one_chunk(self):
        # The older fingerprint test, in the class above, patches json.dumps
        # only. It cannot see a chunk that goes to JSONEncoder.encode. This
        # test records both calls.
        sizes = []
        real_encoder = json.JSONEncoder
        real_dumps = json.dumps

        class RecordingEncoder(real_encoder):
            def encode(self, value):
                if isinstance(value, (list, tuple, dict)):
                    sizes.append(len(value))
                return super().encode(value)

        def recording_dumps(value, *args, **kwargs):
            if isinstance(value, (list, tuple, dict)):
                sizes.append(len(value))
            return real_dumps(value, *args, **kwargs)

        values = [i % 7 for i in range(1_050)]  # INVENTED
        with mock.patch.object(executor, "_REVISION_CHUNK", 100):
            with mock.patch.object(executor.json, "JSONEncoder", RecordingEncoder):
                with mock.patch.object(executor.json, "dumps", recording_dumps):
                    digest = executor._result_revision(values, "age")

        self.assertTrue(sizes, "the test saw no call of the JSON encoder")
        self.assertLessEqual(max(sizes), 100)
        self.assertEqual(former_result_revision(values, "age"), digest)


if __name__ == "__main__":
    unittest.main()
