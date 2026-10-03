"""The lighter checks and every category in LOGIC (2026-10-02).

The owner asked about the 11 common checks: "Are these useful bec some of
them could be excessive and not really value adding..." The plan of the
lighter checks has four groups (keep; flags with counts; fold into the
submit step; remove from each card), and the owner answered "Ok". On the
age card he said: "It should just show me the numbers rather than deny the
coding proposal." On LOGIC: "all the source variable categories should be
shown and mapped to missing rather than hiding them in 'otherwise'. Also,
if you have nothing to code to missing, no need to show otherwise -->
missing".

Each rule has a test in both directions: the lighter check does not stop
correct work, and it does not miss a fault. Every survey, column, code and
value in here is invented. No test makes a model call or a network call.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import random
import sys
import unittest
from unittest import mock

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer as checks  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import specialized_checks  # noqa: E402
import test_constructions as constructions_tests  # noqa: E402
import test_household_fill as fill_tests  # noqa: E402
import test_skip_aware_routes as skip_tests  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_checker_layer import (  # noqa: E402
    REVISION, SHARED_PAYLOAD_SHA256, context, finding, handler_result, proposal,
    row_key_receipt,
)
import test_proposal_review as review_tests  # noqa: E402
from test_variable_executor import TYPES, columns, copy_proposal, fixed_proposal  # noqa: E402

NAN = float("nan")


def names(report):
    return [item["check"] for item in report["findings"]]


def read_only(values, dtype=None):
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


# ---------------------------------------------------------------------------
# Fold into the submit step: the one proposal line
# ---------------------------------------------------------------------------


class SubmissionReceiptTests(unittest.TestCase):
    """The proposal line reuses the receipt of the submit step."""

    def setUp(self):
        self.p = proposal()
        sid = self.p["sources"][0]["id"]
        self.before = {sid: [20, 30, None], "id": [1, 2, 3]}
        self.after = {**self.before, "age": [20, 30, None]}

    def context(self, receipt=None, **extra):
        found = context(3, row_keys=["id"], row_key_receipt=row_key_receipt(3, ["id"]),
                        **extra)
        if receipt is not None:
            found["submission_receipt"] = receipt
        return found

    def check(self, p, receipt=None, after=None):
        return checks.check_result("age", self.before, after or self.after,
                                   proposal=p, context=self.context(receipt))

    def test_a_matching_receipt_gives_one_line_and_no_second_validation(self):
        receipt = checks.submission_receipt(self.p, self.before)
        with mock.patch.object(checks.schema_catalog, "validate_proposal",
                               side_effect=AssertionError("validated again")):
            report = self.check(self.p, receipt)
        line = finding(report, "proposal")
        self.assertEqual(("pass", checks.PROPOSAL_WELL_FORMED), (line["status"], line["message"]))
        self.assertEqual({"basis": "submission",
                          "covers": ["proposal", "sources", "row_stability"]}, line["metrics"])
        self.assertNotIn("sources", names(report))
        self.assertNotIn("row_stability", names(report))
        self.assertIn("proposal", report["checks_ran"])
        self.assertNotEqual("fail", report["status"])

    def test_without_a_receipt_the_three_checks_run_as_before(self):
        report = self.check(self.p)
        self.assertEqual("Proposal schema and internal references validate.",
                         finding(report, "proposal")["message"])
        self.assertEqual("pass", finding(report, "sources")["status"])
        self.assertEqual("pass", finding(report, "row_stability")["status"])

    def test_a_hand_edited_proposal_that_no_longer_validates_fails(self):
        receipt = checks.submission_receipt(self.p, self.before)
        edited = copy.deepcopy(self.p)
        edited["construction"]["source_id"] = "not_a_declared_source"
        report = self.check(edited, receipt)
        self.assertEqual("fail", finding(report, "proposal")["status"])
        self.assertEqual("fail", report["status"])

    def test_an_edited_proposal_that_still_validates_is_validated_again(self):
        receipt = checks.submission_receipt(self.p, self.before)
        edited = copy.deepcopy(self.p)
        edited["construction"]["explanation"] = "An invented new explanation."
        calls = []
        real = checks.schema_catalog.validate_proposal

        def counted(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        with mock.patch.object(checks.schema_catalog, "validate_proposal", counted):
            report = self.check(edited, receipt)
        self.assertEqual([1], calls)
        self.assertEqual("Proposal schema and internal references validate.",
                         finding(report, "proposal")["message"])
        self.assertIn("sources", names(report))

    def test_a_receipt_of_other_columns_or_of_another_shape_is_not_trusted(self):
        other = checks.submission_receipt(self.p, [*self.before, "extra"])
        extra = {**checks.submission_receipt(self.p, self.before), "note": "x"}
        for receipt in (other, extra, {"proposal_revision": "0" * 64}, "receipt"):
            with self.subTest(receipt=str(receipt)[:30]):
                report = self.check(self.p, receipt)
                self.assertEqual("Proposal schema and internal references validate.",
                                 finding(report, "proposal")["message"])

    def test_a_length_difference_still_fails_with_a_receipt(self):
        receipt = checks.submission_receipt(self.p, self.before)
        after = {**self.before, "age": [20, 30]}
        report = self.check(self.p, receipt, after)
        self.assertEqual("fail", finding(report, "row_stability")["status"])

    def test_a_derived_source_that_is_absent_still_fails_with_a_receipt(self):
        p = copy.deepcopy(self.p)
        p["sources"].append({"id": "lstatus", "kind": "derived_source", "missing_codes": []})
        run = checks.Run("age", self.before, self.after, p, self.context(
            checks.submission_receipt(p, self.before)))
        run.submitted = True
        checks._common(run)
        self.assertEqual(("fail", ["lstatus"]),
                         (finding({"findings": run.findings}, "sources")["status"],
                          finding({"findings": run.findings}, "sources")["metrics"]
                          ["missing_columns"]))

    def run_submission(self, checker_context):
        seen = {}
        real = runtime.checker_layer.check_result

        def capture(variable, before, after, **kwargs):
            seen.update(kwargs["context"])
            return real(variable, before, after, **kwargs)

        before = {"raw_value": [21, 0, None]}
        with mock.patch.object(runtime.checker_layer, "check_result", capture):
            checked = runtime.run_submission(
                {"variable": "age", "proposal": self.p},
                expected_variable="age", before=before,
                available_columns=set(before),
                expected_survey_id=self.p["survey_id"], expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={}, checker_context=checker_context,
                executor=lambda block: runtime.ExecutionResult(
                    after={**before, "age": [21, 0, None]}, result_revision="c" * 64),
                column_types={"raw_value": "numeric"})
        return checked, seen, before

    def test_the_runtime_sets_the_receipt_and_replaces_a_supplied_one(self):
        forged = {"proposal_revision": "0" * 64, "columns_revision": "0" * 64}
        checked, seen, before = self.run_submission({
            "actual_revision": copy.deepcopy(REVISION),
            "row_ids_before": [0, 1, 2], "row_ids_after": [0, 1, 2],
            "submission_receipt": forged})
        self.assertEqual(checks.submission_receipt(checked.prepared.proposal, before),
                         seen["submission_receipt"])
        line = finding(checked.report, "proposal")
        self.assertEqual("submission", line["metrics"]["basis"])
        # Row ids are not row keys, so the row check keeps its own line.
        self.assertEqual(["proposal", "sources"], line["metrics"]["covers"])
        self.assertEqual("pass", finding(checked.report, "row_stability")["status"])


# ---------------------------------------------------------------------------
# Remove from each card: input_preservation, mapping and the skip-rule loop
# ---------------------------------------------------------------------------


class InputPreservationTests(unittest.TestCase):
    """The same read-only column is not compared; every other one is."""

    def check(self, before, after):
        return checks.check_result("age", before, {**after, "age": [20, 30]},
                                   context=context(2))

    def counted_equal(self):
        """Count the comparisons of the invented column values 20.5 and
        30.5, which no other check of these cases compares."""
        calls = []
        real = checks.equal

        def counted(a, b):
            if a in (20.5, 30.5) or b in (20.5, 30.5):
                calls.append(1)
            return real(a, b)

        return calls, mock.patch.object(checks, "equal", counted)

    def test_the_same_read_only_column_is_not_compared(self):
        column = read_only([20.5, 30.5])
        calls, patched = self.counted_equal()
        with patched:
            report = self.check({"raw": column}, {"raw": column})
        self.assertEqual("pass", finding(report, "input_preservation")["status"])
        self.assertEqual([], calls)

    def test_a_replaced_column_with_one_changed_value_fails(self):
        report = self.check({"raw": read_only([20.5, 30.5])}, {"raw": read_only([20.5, 31.0])})
        preservation = finding(report, "input_preservation")
        self.assertEqual(("fail", ["raw"]), (preservation["status"],
                                             preservation["metrics"]["columns"]))

    def test_a_writable_array_or_a_list_gets_the_full_comparison(self):
        for column in (np.array([20.5, 30.5]), [20.5, 30.5]):
            with self.subTest(kind=type(column).__name__):
                calls, patched = self.counted_equal()
                with patched:
                    report = self.check({"raw": column}, {"raw": column})
                self.assertEqual("pass", finding(report, "input_preservation")["status"])
                self.assertEqual(2, len(calls))

    def test_a_lost_column_and_an_unpreserved_raw_target_still_fail(self):
        column = read_only([20.0, 30.0])
        report = checks.check_result("age", {"raw": column, "age": column},
                                     {"age": [20, 30]}, context=context(2))
        self.assertEqual(["raw", "age"],
                         finding(report, "input_preservation")["metrics"]["columns"])


class TheExecutorNeverWritesAnInputTests(unittest.TestCase):
    """The executor writes no input column; the read-only flag is the guard.

    The checker no longer compares a column that is the same read-only object
    in the input and the result (InputPreservationTests), so these executor
    tests prove that the executor never writes an input column."""

    CASES = (
        ("copy", lambda: copy_proposal(), columns, TYPES),
        ("recode", lambda: geo.subnatid1_recode(), columns, TYPES),
        ("fixed value", fixed_proposal, columns, TYPES),
        ("household fill", fill_tests.recode, fill_tests.data, fill_tests.TYPES),
        ("operation", constructions_tests.pad_proposal,
         lambda: {"raw_value": [111.0, 9811.0, 1.5]}, {"raw_value": "numeric"}),
    )

    @staticmethod
    def kept(before, snapshot):
        """Fail when an input column changed or lost a value."""
        for name, values in snapshot.items():
            now = list(before[name])
            if len(now) != len(values) or any(
                    not checks.equal(a, b) for a, b in zip(values, now)):
                raise AssertionError(f"The executor wrote the input column {name}.")

    def run_case(self, make, data, types, *, writable_arrays):
        before = data()
        if writable_arrays:
            before = {name: np.array(values, dtype=object) for name, values in before.items()}
        snapshot = {name: copy.deepcopy(list(values)) for name, values in before.items()}
        result = executor.execute_variable(make(), before, column_types=types,
                                           copy_inputs=False)
        return before, snapshot, result

    def test_the_executor_writes_no_input_column(self):
        for label, make, data, types in self.CASES:
            for writable_arrays in (False, True):
                with self.subTest(case=label, arrays=writable_arrays):
                    before, snapshot, result = self.run_case(
                        make, data, types, writable_arrays=writable_arrays)
                    self.kept(before, snapshot)
                    # The result holds the input objects themselves: no copy
                    # and no write.
                    for name in before:
                        if name in result.result.after:
                            self.assertIs(before[name], result.result.after[name])

    def test_lstatus_writes_no_input_column(self):
        before = skip_tests.table_columns()
        snapshot = copy.deepcopy(before)
        executor.execute_lstatus(skip_tests.skip_proposal(), before, copy_inputs=False)
        self.kept(before, snapshot)

    def test_a_read_only_input_stops_a_write(self):
        column = read_only([1.0, 2.0])
        with self.assertRaises(ValueError):
            column[0] = 9.0
        self.assertEqual([1.0, 2.0], list(column))

    def test_the_check_catches_an_executor_that_writes(self):
        # The other direction: an executor that writes an input column is
        # caught, by the test helper on a writable list and by the read-only
        # flag on the columns of the run.
        real = executor.execute_variable

        def writing(p, before, **options):
            result = real(p, before, **options)
            before["Region"][0] = 7.0
            return result

        before = columns()
        snapshot = copy.deepcopy(before)
        writing(geo.subnatid1_recode(), before, column_types=TYPES, copy_inputs=False)
        with self.assertRaisesRegex(AssertionError, "wrote the input column Region"):
            self.kept(before, snapshot)
        guarded = {name: read_only(values, dtype=object) for name, values in columns().items()}
        with self.assertRaises(ValueError):
            writing(geo.subnatid1_recode(), guarded, column_types=TYPES, copy_inputs=False)


class MappingTests(unittest.TestCase):
    """For the trusted in-process executor of the run, the mapping line
    does not compute the result a second time. OutsideExecutorReplayTests
    holds the replay of an outside executor."""

    def check(self, p, before, values, **extra):
        variable = p["variable"]
        return checks.check_result(variable, before, {**before, variable: values},
                                   proposal=p, context=context(len(values), **extra))

    def test_the_mapping_line_does_not_compute_the_result_again(self):
        p = geo.subnatid1_recode()
        before = columns()
        values = executor.execute_variable(p, before, column_types=TYPES).result.after["subnatid1"]
        with mock.patch.object(checks, "household_fill", side_effect=AssertionError("fill")), \
                mock.patch.object(checks, "apply_fixed_rules",
                                  side_effect=AssertionError("fixed lines")):
            report = self.check(p, before, values)
        mapping = finding(report, "mapping")
        self.assertEqual(("pass", checks.MAPPING_BY_EXECUTOR),
                         (mapping["status"], mapping["message"]))
        # The observed code 99 that no row maps is still counted.
        self.assertEqual(1, finding(report, "unmapped_codes")["metrics"]["affected_rows"])

    def test_a_recode_that_maps_every_code_gets_no_unmapped_line(self):
        p = geo.subnatid1_recode()
        p["construction"]["mapping"].append(
            {"source_codes": [99], "target": "99 - Other", "evidence_refs": ["e1"]})
        before = columns()
        values = executor.execute_variable(p, before, column_types=TYPES).result.after["subnatid1"]
        self.assertNotIn("unmapped_codes", names(self.check(p, before, values)))

    def test_the_unmapped_count_is_the_count_of_the_old_replay(self):
        rng = random.Random(20261002)
        pool = [1, 2, 3, 1.0, 2.5, True, False, 0, "1", "a", "b", None, NAN, pd.NA,
                np.int64(2), np.float64(3.0), 99, " ", ""]
        p = geo.subnatid1_recode()
        p["construction"]["mapping"] = [
            {"source_codes": [1, "a"], "target": "1 - Alpha", "evidence_refs": ["e1"]},
            {"source_codes": [2.5, False], "target": "2 - Beta", "evidence_refs": ["e1"]}]
        for trial in range(25):
            with self.subTest(trial=trial):
                region = [rng.choice(pool) for _ in range(40)]
                run = checks.Run("subnatid1", {"Region": region},
                                 {"Region": region, "subnatid1": [None] * 40}, p, {})
                checks._mapping(run, None)
                found = [f for f in run.findings if f["check"] == "unmapped_codes"]
                codes = [code for item in p["construction"]["mapping"]
                         for code in item["source_codes"]]
                old = sum(not checks.missing(value) and not checks._has(value, codes)
                          for value in region)
                self.assertEqual(old, found[0]["metrics"]["affected_rows"] if found else 0)

    def test_the_lookup_agrees_with_has_for_every_kind_of_value(self):
        codes = [1, 2.5, True, "1", np.int64(7), None, NAN]
        keys = checks._code_keys(codes)
        for value in (1, 1.0, True, False, 0, 2.5, "1", "2", np.int64(1), np.float64(2.5),
                      np.bool_(True), 7, 7.0, [1], (1,)):
            with self.subTest(value=repr(value)):
                self.assertEqual(checks._has(value, codes),
                                 checks._listed(value, keys, codes))

    def test_an_unresolved_proposal_stays_blocked(self):
        from test_schema_catalog import unresolved
        p = unresolved("urban")
        before = columns()
        report = self.check(p, before, [None] * 5)
        self.assertEqual("blocked", finding(report, "mapping")["status"])
        self.assertEqual("blocked", report["status"])

    def test_independent_expected_values_are_still_compared(self):
        p = geo.subnatid1_recode()
        before = columns()
        values = executor.execute_variable(p, before, column_types=TYPES).result.after["subnatid1"]
        good = self.check(p, before, values, expected_values=list(values))
        self.assertEqual("pass", finding(good, "mapping")["status"])
        wrong = list(values)
        wrong[0] = "2 - Beta"
        bad = self.check(p, before, values, expected_values=wrong)
        self.assertEqual(("fail", 1), (finding(bad, "mapping")["status"],
                                       finding(bad, "mapping")["metrics"]["affected_rows"]))


class OutsideExecutorReplayTests(unittest.TestCase):
    """An outside executor keeps the mapping replay (verifier round 1).

    The approved plan (owner: "Ok") removes the second computation of the
    result because the trusted in-process executor computes it. Nothing
    proves the result of an outside executor, so the runtime marks it, and
    a wrong value from it still fails."""

    REPLAY = "Computed output checked against the declared supported mapping."

    def setUp(self):
        self.p = proposal()

    def submit(self, values, checker_context=None, **options):
        before = {"raw_value": [21, 0, None]}
        found = {"actual_revision": copy.deepcopy(REVISION),
                 "row_ids_before": [0, 1, 2], "row_ids_after": [0, 1, 2],
                 **(checker_context or {})}
        return runtime.run_submission(
            {"variable": "age", "proposal": self.p},
            expected_variable="age", before=before, available_columns=set(before),
            expected_survey_id=self.p["survey_id"], expected_row_unit="person",
            expected_input_revision=REVISION,
            expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
            proposal_schema=runtime.proposal_transport.load_output_schema("age"),
            approved_dependencies={}, checker_context=found,
            executor=lambda block: runtime.ExecutionResult(
                after={**before, "age": list(values)}, result_revision="c" * 64),
            column_types={"raw_value": "numeric"}, **options)

    def test_a_wrong_value_from_an_outside_executor_fails(self):
        checked = self.submit([99, 0, None])
        mapping = finding(checked.report, "mapping")
        self.assertEqual(("fail", self.REPLAY, 1),
                         (mapping["status"], mapping["message"],
                          mapping["metrics"]["affected_rows"]))
        self.assertEqual("fail", checked.report["status"])
        with self.assertRaisesRegex(runtime.PromotionError, "cannot be approved"):
            runtime.approve_result(checked, human_decision="approve",
                                   review_acknowledged=True,
                                   approval_scope=runtime.COMPLETE_APPROVAL_SCOPE)

    def test_a_correct_value_from_an_outside_executor_passes(self):
        checked = self.submit([21, 0, None])
        mapping = finding(checked.report, "mapping")
        self.assertEqual(("pass", self.REPLAY), (mapping["status"], mapping["message"]))
        self.assertNotEqual("fail", checked.report["status"])

    def test_a_caller_cannot_turn_the_replay_off_through_the_context(self):
        checked = self.submit([99, 0, None], {"outside_executor": False})
        self.assertEqual("fail", finding(checked.report, "mapping")["status"])

    def test_the_trusted_in_process_executor_skips_the_replay(self):
        with mock.patch.object(checks, "_replayed_mapping",
                               side_effect=AssertionError("replayed")):
            checked = self.submit([21, 0, None], defensive_copy_before=False)
        mapping = finding(checked.report, "mapping")
        self.assertEqual(("pass", checks.MAPPING_BY_EXECUTOR),
                         (mapping["status"], mapping["message"]))

    def test_check_result_replays_only_with_the_trusted_key(self):
        before = {"raw_value": [21, 0, None]}
        after = {**before, "age": [99, 0, None]}
        marked = checks.check_result("age", before, after, proposal=self.p,
                                     context=context(3, outside_executor=True))
        self.assertEqual("fail", finding(marked, "mapping")["status"])
        for value in (None, False, 1, "true"):
            with self.subTest(outside_executor=value):
                extra = {} if value is None else {"outside_executor": value}
                plain = checks.check_result("age", before, after, proposal=self.p,
                                            context=context(3, **extra))
                self.assertEqual(checks.MAPPING_BY_EXECUTOR,
                                 finding(plain, "mapping")["message"])

    def test_an_outside_executor_keeps_the_route_replay_of_lstatus(self):
        p = json.loads((HERE / "schema_fixtures" / "lstatus-routing.json")
                       .read_text(encoding="utf-8"))
        before = {"q1": [1, 1], "q2": [1, None], "age": [30, 30], "minlaborage": [15, 15]}
        ctx = {"expected_revision": copy.deepcopy(REVISION),
               "actual_revision": copy.deepcopy(REVISION),
               "row_ids_before": [0, 1], "row_ids_after": [0, 1],
               "outside_executor": True}
        wrong = checks.check_result("lstatus", before, {**before, "lstatus": [1, 3]},
                                    proposal=p, context=ctx)
        self.assertEqual("fail", finding(wrong, "mapping")["status"])
        self.assertIn("route_states", names(wrong))
        right = checks.check_result("lstatus", before, {**before, "lstatus": [1, None]},
                                    proposal=p, context=ctx)
        self.assertEqual("pass", finding(right, "mapping")["status"])


class SkipRuleOnceTests(unittest.TestCase):
    """The skip rule of each question is computed once per card, with the
    same counts as the row-by-row lookup of before."""

    @staticmethod
    def old_counts(p, before, values):
        """The question_universe loop of 50e84e0: the rule looked up on every
        row, through a reader that caches nothing."""

        class Uncached(checks.Run):
            def question_parts(self, qid):
                self._question_parts = {}
                return super().question_parts(qid)

        run = Uncached(p["variable"], before, {**before, p["variable"]: values}, p,
                       context(len(values)))
        found = {}
        for question in p.get("questions", []):
            bindings = [b for b in p.get("bindings", [])
                        if b.get("question_id") == question["id"]]
            bad = unknown = 0
            for i in range(run.n):
                answered = any(not checks.missing(run.source_value(sid, i))
                               for b in bindings for sid in b.get("source_ids", []))
                applies = run.condition(checks.usable_applies_if(
                    question, p.get("bindings", [])), i, applicability=True)
                bad += answered and (applies is False or applies is checks.NOT_APPLICABLE)
                unknown += answered and applies is None
            found[question["id"]] = (int(bad), int(unknown))
        return found

    @staticmethod
    def new_counts(report):
        found = {}
        for item in report["findings"]:
            if item["check"] == "question_universe":
                found.setdefault(item["metrics"]["question_id"], [0, 0])[0] = \
                    item["metrics"]["affected_rows"]
            if item["check"] == "question_universe_unknown":
                found.setdefault(item["metrics"]["question_id"], [0, 0])[1] = \
                    item["metrics"]["affected_rows"]
        return {key: tuple(value) for key, value in found.items()}

    def cases(self):
        table = skip_tests.skip_proposal()
        yield "skip table", table, skip_tests.table_columns()
        unbound = skip_tests.skip_proposal()
        for question in unbound["questions"]:
            if question["id"] == "SEARCH":
                question["applies_if"] = {"input": {"question_id": "WORK"},
                                          "operator": "eq", "value": 2}
        yield "search after work", unbound, skip_tests.table_columns()
        routing = proposal("lstatus-routing")
        routing["questions"][1]["applies_if"] = {
            "input": {"question_id": "Q1"}, "operator": "eq", "value": 2}
        yield "lstatus routing", routing, {"q1": [1, 2, None, 1, 2], "q2": [1, 2, 1, None, 1]}

    def test_the_counts_equal_the_row_by_row_lookup(self):
        for label, p, before in self.cases():
            with self.subTest(case=label):
                values = executor.execute_lstatus(p, before).result.after["lstatus"]
                report = checks.check_result("lstatus", before, {**before, "lstatus": values},
                                             proposal=p, context=context(len(values)))
                old = self.old_counts(p, before, values)
                self.assertEqual(old, self.new_counts(report))

    def test_a_stored_answer_outside_the_skip_rule_is_still_counted(self):
        p = proposal("lstatus-routing")
        p["questions"][1]["applies_if"] = {
            "input": {"question_id": "Q1"}, "operator": "eq", "value": 2}
        before = {"q1": [1, 1], "q2": [1, None]}
        report = checks.check_result("lstatus", before, {**before, "lstatus": [1, 1]},
                                     proposal=p, context=context(2))
        line = next(item for item in report["findings"]
                    if item["check"] == "question_universe"
                    and item["metrics"]["question_id"] == "Q2")
        self.assertEqual(("review", 1), (line["status"], line["metrics"]["affected_rows"]))

    def test_the_rule_of_a_question_is_computed_once_per_card(self):
        p, before = skip_tests.skip_proposal(), skip_tests.table_columns()
        values = executor.execute_lstatus(p, before).result.after["lstatus"]
        calls = []
        real = checks.usable_applies_if

        def counted(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        with mock.patch.object(checks, "usable_applies_if", counted):
            checks.check_result("lstatus", before, {**before, "lstatus": values},
                                proposal=p, context=context(len(values)))
        # Each question at most three times (its universe line, the reader
        # cache and the list of the used questions), never once per row.
        self.assertLessEqual(len(calls), 3 * len(p["questions"]))


# ---------------------------------------------------------------------------
# Flags with counts, never a fail
# ---------------------------------------------------------------------------


class UniverseTests(unittest.TestCase):
    def test_a_value_outside_the_universe_is_a_review_with_its_count(self):
        p = proposal()
        sid = p["sources"][0]["id"]
        p["scope"]["applies_if"] = {"input": {"source_id": sid}, "operator": "ge", "value": 15}
        before = {sid: [10, 20, 30]}
        report = checks.check_result("age", before, {**before, "age": [10, 20, 30]},
                                     proposal=p, context=context(3))
        universe = finding(report, "universe")
        self.assertEqual(("review", 1), (universe["status"], universe["metrics"]["affected_rows"]))
        self.assertNotEqual("fail", report["status"])
        inside = checks.check_result("age", before, {**before, "age": [None, 20, 30]},
                                     proposal=p, context=context(3))
        self.assertEqual(("pass", 0), (finding(inside, "universe")["status"],
                                       finding(inside, "universe")["metrics"]["affected_rows"]))

    def test_a_malformed_universe_mask_still_fails(self):
        report = checks.check_result("age", {"raw_value": [20]}, {"raw_value": [20], "age": [20]},
                                     proposal=proposal(),
                                     context=context(1, universe_mask=[True, False]))
        self.assertIn(("universe", "fail"), [(item["check"], item["status"])
                                            for item in report["findings"]])


class PlausibilityTests(unittest.TestCase):
    """Each plausibility check is a review with its count, never a fail."""

    CASES = (
        ("household_size_positive", "hsize", "relationship_hsize",
         {"hsize": [0, 2], "hhid": [1, 2]}, {"complete_roster": False}),
        ("interval_nonnegative", "firmsize_u", "interval_bounds",
         {"firmsize_u": [-1, 5], "firmsize_l": [1, 1], "lstatus": [1, 1]}, {}),
        ("weekly_hours", "whours", "work_time", {"whours": [168, 40], "lstatus": [1, 1]}, {}),
        ("wage_nonnegative", "wage_no_compen", "wage",
         {"wage_no_compen": [-5, 10], "lstatus": [1, 1]}, {}),
        ("weight_positive", "weight", "weight", {"weight": [-1.0, 2.0]}, {}),
        ("annual_hours_nonnegative", "t_hours_total", "work_time",
         {"t_hours_total": [-1, 100]}, {}),
        ("job_count", "njobs", "job_count", {"njobs": [-1, 1], "lstatus": [1, 1]}, {}),
        ("job_count_integer", "njobs", "job_count", {"njobs": [1.5, 1], "lstatus": [1, 1]}, {}),
    )

    def test_a_value_outside_the_bound_is_a_review_with_its_count(self):
        for check, variable, group, after, ctx in self.CASES:
            with self.subTest(check=check):
                result = handler_result(variable, group, after, ctx=ctx)
                line = finding(result, check)
                self.assertEqual(("review", 1), (line["status"], line["metrics"]["affected_rows"]))
                self.assertIn(check, specialized_checks.PLAUSIBILITY_CHECKS)

    def test_a_value_inside_the_bound_passes(self):
        for check, variable, group, after, ctx in self.CASES:
            with self.subTest(check=check):
                clean = {name: ([2, 3] if name == variable else values)
                         for name, values in after.items()}
                line = finding(handler_result(variable, group, clean, ctx=ctx), check)
                self.assertEqual(("pass", 0), (line["status"], line["metrics"]["affected_rows"]))

    def test_the_documented_maximum_is_a_review(self):
        p = proposal()
        p["variable"] = "njobs"
        p["domain"] = {"documented_maximum": 2}
        line = finding(handler_result("njobs", "job_count", {"njobs": [3, 1], "lstatus": [1, 1]},
                                      p=p), "job_count_documented_maximum")
        self.assertEqual(("review", 1), (line["status"], line["metrics"]["affected_rows"]))

    def test_a_type_fault_still_fails(self):
        report = checks.check_result("whours", {"raw_value": ["x"]},
                                     {"raw_value": ["x"], "whours": ["x"]}, context=context(1))
        self.assertEqual("fail", finding(report, "type_domain")["status"])
        self.assertEqual("fail", report["status"])


class ProvidedComparisonTests(unittest.TestCase):
    """More than 10 disagreements in a group: a flag, and no paid revision."""

    setUp = review_tests.ProposalReviewTests.setUp
    tearDown = review_tests.ProposalReviewTests.tearDown
    checked = review_tests.ProposalReviewTests.checked
    comparison_checker = review_tests.ProposalReviewTests.comparison_checker
    screen = staticmethod(review_tests.ProposalReviewTests.screen)

    def persisted(self, *findings):
        from dataclasses import replace
        checked = self.checked("pass")
        report = dict(checked.report)
        report["findings"] = [*report["findings"], *findings]
        counts = {}
        for item in report["findings"]:
            counts[item["status"]] = counts.get(item["status"], 0) + 1
        report["summary"] = counts
        report["status"] = next((name for name in ("fail", "blocked", "review")
                                 if counts.get(name)), "pass")
        checked = replace(checked, report=report, checker_status=report["status"],
                          checker_report_revision=runtime._canonical_revision(report))
        review.persist_checked_attempt(self.root, checked)

    def comparison(self, status):
        finding = copy.deepcopy(self.comparison_checker(11)["report"]["findings"][0])
        finding["status"] = status
        return finding

    def complete(self):
        """The fixture proposal is partial, and a partial proposal starts
        the revision by itself (unchanged). This makes it complete."""
        self.proposal["status"] = "proposed"
        self.proposal["limitations"] = []
        card_tests.write_json(self.root / "proposal.json", self.proposal)
        acceptance = json.loads((self.root / "acceptance.json").read_text())
        acceptance["proposal"] = card_tests.pointer(self.root / "proposal.json")
        card_tests.write_json(self.root / "acceptance.json", acceptance)

    def test_a_review_comparison_starts_no_revision(self):
        self.complete()
        self.persisted(self.comparison("review"))
        self.assertIsNone(review.revision_context(self.root))

    def test_a_real_fail_of_another_check_still_starts_the_revision(self):
        other = {"check": "type_domain", "status": "fail", "message": "A type fault.",
                 "metrics": {"affected_rows": 1, "type_rows": 1}}
        self.complete()
        self.persisted(self.comparison("review"), other)
        context = review.revision_context(self.root)
        self.assertIsNotNone(context)
        self.assertEqual([{"status": "review", "metrics": self.comparison("review")["metrics"]}],
                         context["provided_comparison"])

    def test_the_card_line_is_a_flag_with_the_counts(self):
        screen, _ = self.screen()
        checker = {"report": {"findings": [self.comparison("review")]}}
        lines = review._comparison_lines(screen, self.proposal, checker)
        # CHANGED (2026-10-02, one fact a line): the counts are fact lines,
        # in place of "70,805 agree, 11 disagree (employed 11," on one line.
        # Owner, 2026-10-02: "Card universe line two lines yes". The flag
        # mark stays on the first line, and every count stays.
        self.assertIn("\n".join(["  agree          70,805", "  disagree       11",
                                 "    employed     11"]), "\n".join(lines))
        self.assertTrue(lines[0].startswith(screen.marks["flag"]))
        old = {"report": {"findings": [self.comparison("fail")]}}
        self.assertTrue(review._comparison_lines(screen, self.proposal, old)[0]
                        .startswith(screen.marks["fail"]))


class ReportTests(unittest.TestCase):
    def test_the_report_records_the_checks_that_ran(self):
        report = checks.check_result("age", {"raw_value": [20]},
                                     {"raw_value": [20], "age": [20]},
                                     proposal=proposal(), context=context(1))
        self.assertEqual(list(dict.fromkeys(names(report))), report["checks_ran"])
        self.assertEqual("checker_assignment", report["checks_ran"][0])


# ---------------------------------------------------------------------------
# The card: the flag lines and every category in LOGIC
# ---------------------------------------------------------------------------


def plain_screen():
    lines = []
    return plan_page.Screen(say=lines.append, ask=lambda prompt: None), lines


class FlagLineTests(unittest.TestCase):
    def checker(self, *findings):
        return {"report": {"findings": list(findings)}}

    def test_the_universe_and_plausibility_lines_give_their_counts(self):
        screen, _ = plain_screen()
        p = {"scope": {"row_unit": "person"}}
        checker = self.checker(
            {"check": "universe", "status": "review", "metrics": {"affected_rows": 12}},
            {"check": "household_size_positive", "status": "review",
             "metrics": {"affected_rows": 1}},
            {"check": "universe", "status": "pass", "metrics": {"affected_rows": 0}})
        self.assertEqual(["flag 12 people outside the universe have a value",
                          "flag household size below 1: 1 person"],
                         review.check_flag_lines(screen, p, checker))
        one = self.checker({"check": "universe", "status": "review",
                            "metrics": {"affected_rows": 1}})
        self.assertEqual(["flag 1 person outside the universe has a value"],
                         review.check_flag_lines(screen, p, one))

    def test_no_line_without_a_count_or_for_a_line_the_card_shows(self):
        screen, _ = plain_screen()
        checker = self.checker(
            {"check": "weekly_hours", "status": "review", "metrics": {"affected_rows": 2}},
            {"check": "evidence", "status": "review", "metrics": {}})
        self.assertEqual([], review.check_flag_lines(screen, {}, checker,
                                                     shown=("weekly_hours",)))
        self.assertEqual(["flag below 0 or 168 hours or more: 2 rows"],
                         review.check_flag_lines(screen, {}, checker))

    def test_every_plausibility_check_has_card_words(self):
        self.assertEqual(set(specialized_checks.PLAUSIBILITY_CHECKS),
                         set(review._PLAUSIBILITY_WORDS))

    def test_the_band_mark_follows_the_plausibility_check(self):
        self.assertEqual("flag", review.plausibility_mark(self.checker(
            {"check": "weekly_hours", "status": "review", "metrics": {}})))
        self.assertEqual("fail", review.plausibility_mark(self.checker(
            {"check": "weekly_hours", "status": "fail", "metrics": {}})))


def counted_categories(withheld=(), no_counts=()):
    """The invented profile of test_variable_card, with a count per code."""
    found = card_tests.categories()
    counts = {"1.0": 120, "2.0": 80, "3.0": 40, "99.0": 7}
    for column in found["columns"]:
        if column["variable"] in withheld:
            column["status"] = "withheld"
            column["values"] = []
        for value in column["values"]:
            if column["variable"] not in no_counts:
                value["n_obs"] = counts.get(value["raw_value"], 5)
    return found


class EveryCategoryTests(unittest.TestCase):
    """The recode table lists every observed code with its rows and target."""

    def setUp(self):
        card_tests.VariableCardTests.setUp(self)

    attempt = card_tests.VariableCardTests.attempt
    card = card_tests.VariableCardTests.card
    screen = staticmethod(card_tests.VariableCardTests.screen)

    def profile(self, value):
        card_tests.write_json(self.shared.parent / "categorical-profiles.json", value)

    def logic(self, proposal, name="a-1", before=None):
        lines = self.card(self.attempt(proposal, name=name, before=before))
        start = next(index for index, line in enumerate(lines) if line.startswith("LOGIC"))
        end = next(index for index in range(start + 1, len(lines))
                   if not lines[index].startswith(" ") or not lines[index].strip())
        return [line[11:] for line in lines[start:end]]

    def test_every_observed_code_has_a_row_and_no_otherwise_line(self):
        self.profile(counted_categories())
        rows = self.logic(geo.subnatid1_recode())
        self.assertEqual(["recode Region to subnatid1",
                          '  1 "Alpha"   120  -> "1 - Alpha"',
                          '  2 "Beta"     80  -> "2 - Beta"',
                          '  3 "Gamma"    40  -> "3 - Gamma"',
                          '  99 "Other"    7  -> missing'], rows)

    def test_a_mapped_code_that_nobody_has_counts_zero(self):
        self.profile(counted_categories())
        p = geo.subnatid1_recode()
        p["construction"]["mapping"].append(
            {"source_codes": [4], "target": "4 - Delta", "evidence_refs": ["e1"]})
        rows = self.logic(p)
        self.assertIn('  4 (no label)    0  -> "4 - Delta"', rows)
        self.assertFalse(any("otherwise" in row for row in rows))

    def test_a_withheld_profile_keeps_the_otherwise_line(self):
        self.profile(counted_categories(withheld=("Region",)))
        rows = self.logic(geo.subnatid1_recode())
        self.assertEqual(3, len([row for row in rows if "->" in row and "otherwise" not in row]))
        self.assertRegex(rows[-1], r"^  otherwise\s+-> missing$")

    def test_a_kept_code_says_keep_the_source_code(self):
        # industry_orig keeps a code that no row maps
        # (preserve_nonmissing_source): its rows say so, and no otherwise
        # line shows. With a withheld profile the otherwise line keeps it.
        from test_variable_executor import industry_recode
        found = counted_categories()
        found["columns"].append({
            "variable": "raw_value", "kind": "numeric", "status": "enumerated",
            "values": [{"raw_value": "0.0", "effective_value_label": "", "n_obs": 1},
                       {"raw_value": "1.0", "effective_value_label": "", "n_obs": 2},
                       {"raw_value": "25.0", "effective_value_label": "", "n_obs": 1}]})
        self.profile(found)
        before = {"raw_value": [1.0, 25.0, NAN, 1.0, 0.0]}
        types = mock.patch.dict(card_tests.TYPES, {"raw_value": "numeric"})
        with types:
            rows = self.logic(industry_recode(), name="a-2", before=before)
        self.assertEqual(["recode raw_value to industry_orig",
                          "  0 (no label)   1  -> keep the source code",
                          '  1 (no label)   2  -> "0001"',
                          "  25 (no label)  1  -> keep the source code"], rows)
        self.assertFalse(any("otherwise" in row for row in rows))
        found["columns"][-1].update(status="withheld", values=[])
        self.profile(found)
        with types:
            rows = self.logic(industry_recode(), name="a-3", before=before)
        self.assertRegex(rows[-1], r"^  otherwise\s+-> keep the source code$")

    def test_a_declared_missing_code_says_missing(self):
        self.profile(counted_categories())
        p = geo.subnatid1_recode()
        p["sources"][0]["missing_codes"] = [3]
        rows = self.logic(p)
        self.assertIn('  3 "Gamma"    40  -> missing', rows)
        # The row says what the executor does: the declared missing code 3
        # gives no value, although a mapping row lists it.
        result = executor.execute_variable(p, columns(), column_types=TYPES)
        self.assertIsNone(result.result.after["subnatid1"][2])

    def test_codes_with_no_count_are_listed_without_a_count(self):
        self.profile(counted_categories(no_counts=("Region",)))
        rows = self.logic(geo.subnatid1_recode())
        self.assertEqual('  99 "Other"  -> missing', rows[-1])
        self.assertFalse(any("otherwise" in row for row in rows))


if __name__ == "__main__":
    unittest.main()
