"""A weight that the survey file stores as text.

Added (2026-11-14, text weight). The owner chose a separate number step that
the block drops at its end. A text weight or weight_q source with the key
"conversion": "text_to_number" becomes a number in a copy or in a formula. A
text that is not a number becomes missing, and a weight of 0 or less becomes
missing on every weight card. The card counts the rows of each reason. The
Fill agent gets a formula fault on a text column at submit, with its reason.

Every column, text and value in here is INVENTED. The run test uses the
invented survey of the whole run (run_fixtures.py) with one more invented
text column. One scripted runner answers every session, so no model call and
no network call happen.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer as checks  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import template_adapter as adapter  # noqa: E402
from test_arithmetic import arithmetic_proposal, col, num  # noqa: E402
from test_constructions import context, mapping  # noqa: E402
from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402
from test_schema_catalog import base  # noqa: E402
from test_template_adapter import render  # noqa: E402
from test_weight_card import WeightRunCase  # noqa: E402
import test_approved_columns as job  # noqa: E402

TEXT_REASON = "The formula column raw_weight is not a number column. It is a text column."


def text_weight(key: bool) -> dict:
    """An INVENTED weight: the text column raw_weight times 1000."""
    proposal = base("weight")
    proposal["sources"] = [{"id": "raw_weight", "kind": "raw_answer", "missing_codes": []}]
    if key:
        proposal["sources"][0]["conversion"] = "text_to_number"
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": "raw_weight",
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "arithmetic",
        "formula": {"multiply": [col("raw_weight", "thousands of people"), num(1000)]},
        "evidence_refs": ["e1"], "explanation": "An invented formula of the test."}
    # The invented survey holds a column weight, so the proposal keeps it.
    proposal["preserve_and_compare"] = {
        "provided_source_ids": ["weight"],
        "preserved_names": [{"source_id": "weight", "name": "weight_provided"}],
        "comparison": "requested", "reason": "Keep the delivered weight."}
    proposal["sources"].append({"id": "weight", "kind": "raw_answer", "missing_codes": []})
    return proposal


# Test 1: the INVENTED texts of the read rule. "1d3", "1D3" and "1.0X+3" are
# texts that Stata real() reads, and "1_000" is a text that Python float()
# reads. The rule gives missing for each of them.
TEXTS = ["1234.5", "", "0", "-99", "NA", "1,234.5", "1d3", "1D3", "1.0X+3", "1_000"]
STRING = {"raw_weight": "string"}


def keyed(proposal: dict) -> dict:
    """The proposal with the key on its source raw_weight."""
    for source in proposal["sources"]:
        if source["id"] == "raw_weight":
            source["conversion"] = "text_to_number"
    return proposal


def weight_copy(conversion: str, variable: str = "weight") -> dict:
    proposal = base(variable)
    proposal["sources"] = [{"id": "raw_weight", "kind": "raw_answer", "missing_codes": []}]
    proposal["construction"] = {"strategy": "direct_copy", "source_id": "raw_weight",
                                "conversion": conversion, "evidence_refs": ["e1"],
                                "explanation": "An invented copy."}
    return proposal


def by_periods() -> dict:
    proposal = base("weight")
    proposal["sources"] = [{"id": "raw_weight", "kind": "raw_answer", "missing_codes": []},
                           {"id": "quarter", "kind": "raw_answer", "missing_codes": []}]
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "divide_by_periods",
        "source_id": "raw_weight", "period_id": "quarter", "evidence_refs": ["e1"],
        "explanation": "An invented pooled weight."}
    return proposal


class TheReadRuleTests(unittest.TestCase):
    """Test 1: the copy and the formula, in the executor and in the replay."""

    def replay(self, proposal, before, after):
        return mapping(checks.check_result(
            "weight", before, after, proposal=proposal,
            context=context(len(TEXTS), outside_executor=True)))

    def test_each_path_reads_the_same_numbers_and_counts_each_reason(self):
        before = {"raw_weight": list(TEXTS)}
        for name, proposal in (
                ("copy", weight_copy("identity")),
                ("copy lossless_numeric", weight_copy("lossless_numeric")),
                ("formula", arithmetic_proposal("weight", {"multiply": [
                    col("raw_weight", "people"), num(1)]}))):
            with self.subTest(name):
                proposal = keyed(proposal)
                run = executor.execute_variable(proposal, before, column_types=STRING)
                values = list(run.result.after["weight"])
                self.assertEqual([1234.5] + [None] * 9, values)
                self.assertEqual(TEXTS, list(run.result.after["raw_weight"]))
                self.assertEqual([{"column": "raw_weight", "not_a_number_rows": 6}],
                                 run.display["number_reads"])
                self.assertEqual(2, run.display["not_positive_rows"])
                self.assertEqual("pass", self.replay(proposal, before,
                                                     run.result.after)["status"])
                # The other direction: "1d3" read as 1000, as Stata real()
                # reads it, fails the replay.
                wrong = [*values[:6], 1000, *values[7:]]
                found = self.replay(proposal, before, {**run.result.after, "weight": wrong})
                self.assertEqual(("fail", 1),
                                 (found["status"], found["metrics"]["affected_rows"]))

    def test_a_number_weight_of_0_or_less_becomes_missing(self):
        run = executor.execute_variable(weight_copy("identity"),
                                        {"raw_weight": [1.25, 0.0, -1.5, None]},
                                        column_types={"raw_weight": "numeric"})
        self.assertEqual([1.25, None, None, None], list(run.result.after["weight"]))
        self.assertEqual(2, run.display["not_positive_rows"])
        self.assertNotIn("number_reads", run.display)

    def test_a_retained_weight_may_lose_only_its_values_of_0_or_less(self):
        from test_weight_card import weight_retained  # noqa: PLC0415

        before = {"weight": [1.25, -1.5, 0.75]}

        def preservation(after):
            report = checks.check_result("weight", before, {"weight": after},
                                         proposal=weight_retained(),
                                         context=context(3, outside_executor=True))
            return next(item["status"] for item in report["findings"]
                        if item["check"] == "input_preservation")

        self.assertEqual("pass", preservation([1.25, None, 0.75]))
        # The other direction: another changed row still fails.
        self.assertEqual("fail", preservation([1.0, None, 0.75]))


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class TheStataParityTests(unittest.TestCase):
    """Test 2: Python and the do-file give the same rows. The block drops
    its number step."""

    def test_python_and_stata_give_the_same_rows(self):
        data = {"raw_weight": ["1.25", " 2 ", "NA", "-99", "", "0.5"],
                "quarter": [1.0, 2.0, 1.0, 2.0, 1.0, 2.0]}
        types = {"raw_weight": "string", "quarter": "numeric"}
        text = ["clear all", "set more off"]
        for name, proposal in (
                ("formula", arithmetic_proposal("weight", {"multiply": [
                    col("raw_weight", "thousands of people"), num(1000)]})),
                ("periods", by_periods())):
            proposal = keyed(proposal)
            values = list(executor.execute_variable(
                proposal, data, column_types=types).result.after["weight"])
            if name == "formula":
                self.assertEqual([1250.0, 2000.0, None, None, None, 500.0], values)
            block = render(proposal, column_types=types, available_columns=set(data))
            self.assertIn("gen double raw_weight_str_0 = real(strtrim(raw_weight))", block)
            self.assertIn("drop raw_weight_str_0", block)
            self.assertIn("replace weight = . if weight <= 0", block)
            text += [f"* case: {name}", *setup_lines(data, types), block.rstrip("\n"),
                     *assertion_lines("weight", values),
                     "capture confirm variable raw_weight_str_0", "assert _rc != 0"]
        text.append('display "TEXT_WEIGHT_PASSED"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn("\nTEXT_WEIGHT_PASSED\n", output, output[-4000:])

    def test_with_no_key_a_text_source_in_a_formula_gets_the_key(self):
        # CHANGED (2026-11-15, the column types): code adds the key, so the
        # block of the formula with no key is the block with the key. The
        # test asserted the refusal TEXT_REASON. Owner, 2026-11-15: "lets
        # make sure nothing will interrupt that or no execution error would
        # occur". A formula of another variable on a text column still
        # refuses (test_text_column_types).
        proposal = arithmetic_proposal("weight", {"multiply": [
            col("raw_weight", "thousands of people"), num(1000)]})
        block = render(proposal, column_types=STRING, available_columns={"raw_weight"})
        self.assertEqual(render(keyed(copy.deepcopy(proposal)), column_types=STRING,
                                available_columns={"raw_weight"}), block)
        self.assertIn("gen double raw_weight_str_0 = real(strtrim(raw_weight))", block)


class TheReasonTests(unittest.TestCase):
    """Test 3: the reason reaches local-failure.json, the card and the [s]
    feedback. An untrusted name gives the general text. A receipt of
    before still reads."""

    def test_only_a_trusted_column_name_gives_the_reason(self):
        error = adapter.UnsupportedConstruction(
            "The formula column raw_weight is not a number column. It is a text column.")
        self.assertEqual(TEXT_REASON, runtime.construction_reason(error, {"raw_weight"}))
        self.assertIsNone(runtime.construction_reason(error, {"other"}))
        self.assertIsNone(runtime.construction_reason(
            adapter.UnsupportedConstruction("Literal '-99' is string: raw_weight"),
            {"raw_weight"}))

    def test_the_receipt_the_card_and_the_feedback_show_the_reason(self):
        import test_category_routes as routes  # noqa: PLC0415

        case = routes.RouteCase("setUp")
        case.setUp()
        self.addCleanup(case.doCleanups)
        proposal = arithmetic_proposal("weight", {"multiply": [
            col("raw_weight", "thousands of people"), num(1000)]})
        roots = []
        for name, reason in (("a-2", TEXT_REASON), ("a-3", None)):
            root = case.harmonization / "variables" / "weight" / "attempts" / name
            routes.write_json(root / "task.json", {
                "schema_version": "1.0", "variable": "weight", "attempt_id": name,
                "shared_payload": routes.pointer(
                    case.shared, case.shared.relative_to(case.harmonization).as_posix())})
            routes.write_json(root / "proposal.json", proposal)
            routes.write_json(root / "acceptance.json", {
                "schema_version": "1.0", "status": "accepted", "variable": "weight",
                "proposal": routes.pointer(root / "proposal.json"),
                "validation": {"schema_valid": True},
                "accepted_at_utc": "2026-11-14T12:00:00+00:00"})
            error = runtime.ProposalConstructionError("The proposal cannot be rendered")
            error.reason = reason
            review.persist_failed_attempt(root, stage="execution", error=error)
            roots.append(root)
        saved = json.loads((roots[0] / review.LOCAL_FAILURE_RECORD).read_text())
        self.assertEqual(TEXT_REASON, saved["reason"])
        # A receipt with no reason, as release 24 wrote it, still reads.
        old = json.loads((roots[1] / review.LOCAL_FAILURE_RECORD).read_text())
        self.assertNotIn("reason", old)
        self.assertIsNotNone(review._read_local_failure(roots[1]))
        screen, lines = routes.RouteCase.screen("k")
        review.review_failed_attempt(roots[0], screen=screen)
        self.assertIn(TEXT_REASON, "\n".join(lines))
        feedback = review._failure_retry_feedback(saved, "Use the key.")
        self.assertIn(TEXT_REASON + " Human review: Use the key.", feedback)
        self.assertNotIn("None", review._failure_retry_feedback(old, "Use the key."))


class TheOtherVariablesTests(unittest.TestCase):
    """Test 4: the rule holds for weight and weight_q only."""

    def test_a_text_whours_copy_still_stops_on_a_text_that_is_not_a_number(self):
        proposal = weight_copy("lossless_numeric", "whours")
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(proposal, {"raw_weight": ["8", "NA"]},
                                      column_types=STRING)
        keyed(proposal)
        with self.assertRaises(Exception) as caught:
            schema_catalog.validate_proposal(proposal)
        self.assertIn("conversion", str(caught.exception))


class TheCheckAtSubmitTests(WeightRunCase):
    """Test 5: the Fill session and the card talk accept a formula on a
    text column with no key, because code adds the key (CHANGED
    2026-11-15, the column types). Before, they refused it with the reason.
    The names of the two tests changed too, so that they say what the tests
    assert. Test 6 keeps the refusal direction."""

    extra = {"raw_weight": ["1.25", "NA", "-99", "2"]}

    def test_the_fill_accepts_a_text_weight_formula_with_no_key(self):
        script = rf.RunScript()
        script.find_columns["weight"] = ["raw_weight"]
        fill = script.fill

        def fill_with_weight(opening):
            calls = fill(opening)
            if any(task["variable"] == "weight" for task in opening["tasks"]["variables"]):
                calls += [("submit_variable_proposal",
                           {"variable": "weight", "proposal": text_weight(key)})
                          for key in (False, True)]
            return calls

        script.fill = fill_with_weight
        ask, lines, held = self.answers("k", "k", "k", "k", "k", "k", "a", "k", "k")
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        replies = [reply for record in script.sessions
                   if record.get("kind") == "section_fill_task"
                   for reply in record["replies"]
                   if reply.get("status") == "repair_required"
                   or reply.get("variable") == "weight"]
        # CHANGED (2026-11-15, the column types): code adds the key to the
        # first submit, which has no key, so the session accepts it and
        # sends no refusal. The test asserted one refusal with TEXT_REASON.
        # Owner, 2026-11-15: "lets make sure nothing will interrupt that or
        # no execution error would occur".
        refused = [reply for reply in replies if reply["status"] == "repair_required"]
        self.assertEqual(0, len(refused), replies)
        self.assertEqual("accepted", replies[0]["status"], replies)
        # The card of the corrected proposal: the line of the text column
        # and one count row for each reason.
        self.assertIn("raw_weight is text, read as a number", text)
        self.assertRegex(text, r"not a number, set to missing +1 ")
        self.assertRegex(text, r"0 or less, set to missing +1 ")
        self.assertIn("flag not a number, set to missing: 1 row", text)
        self.assertIn("weight approved", text)

    def test_the_card_talk_accepts_a_text_weight_formula_with_no_key(self):
        script = rf.RunScript()
        script.find_columns["weight"] = ["raw_weight"]
        script.proposals["weight"] = lambda opening: text_weight(True)
        script.talk_with = lambda opening, first: [
            ("submit_variable_proposal", {"variable": "weight", "proposal": text_weight(key)})
            for key in (False, True)]
        ask, lines, held = self.answers("k", "k", "k", "k", "k", "k", "s",
                                        "Read the text weight as a number.", "", "a",
                                        "k", "k")
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        talk = [reply for record in script.sessions
                if record.get("kind") == "card_conversation_task"
                for reply in record["replies"]]
        # CHANGED (2026-11-15, the column types): code adds the key to the
        # first submit, so the talk accepts it, and the second submit meets
        # the end of the session. The test asserted a refusal of the first
        # submit with TEXT_REASON. Owner, 2026-11-15: "yes lets do the fix
        # as well".
        self.assertEqual(["accepted", "stopped"],
                         [reply.get("status") for reply in talk], talk)
        self.assertIn("weight approved", text)


class TheCheckAtSubmitRefusesTests(job.JobRunCase):
    """Test 6: the check at submit still refuses a formula on a text column
    for a variable that is not a weight. The Fill session of JOB gets the
    reason in the same turn and accepts the corrected proposal.

    Added (2026-11-15, the column types). Test 5 now accepts a text weight,
    so this test keeps the refusal direction of the check at submit."""

    def setUp(self):
        # One more INVENTED column: the hours of the fixture, stored as text.
        real = rf.payload_fixtures.PayloadBuilderTests.plant

        def plant(case, *, extra_columns=None, **options):
            return real(case, extra_columns={**(extra_columns or {}),
                                             "hours_text": ["40", "20", "35", "10"]},
                        **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant):
            super().setUp()

    def test_the_fill_gets_the_reason_for_whours_and_the_corrected_proposal_passes(self):
        # The JOB cards wait for lstatus, so the whole invented run goes.
        script = self.script(whours=lambda opening: arithmetic_proposal(
            "whours", {"multiply": [col("hours_text", "hours"), num(1)]}))
        script.find_columns["whours"] = ["hours_text", "hours"]
        fill = script.fill

        def fill_with_whours(opening):
            calls = fill(opening)
            if any(task["variable"] == "whours" for task in opening["tasks"]["variables"]):
                calls.append(("submit_variable_proposal", {
                    "variable": "whours",
                    "proposal": job.job_copy("whours", "hours", scope_lstatus=True)}))
            return calls

        script.fill = fill_with_whours
        code, lines, _held = self.run_all(script, *job.run_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("whours approved", text)
        replies = [reply for record in script.sessions
                   if record.get("kind") == "section_fill_task"
                   for reply in record["replies"]
                   if reply.get("status") == "repair_required"
                   or reply.get("variable") == "whours"]
        self.assertEqual(["repair_required", "accepted"],
                         [reply["status"] for reply in replies], replies)
        self.assertEqual(
            "The formula column hours_text is not a number column. It is a text column.",
            replies[0]["detail"])
        self.assertEqual(["/construction"], replies[0]["locations"])
        self.assertEqual(["hours"], [item["id"] for item in
                                     self.record("whours", "proposal.json")["sources"]])


if __name__ == "__main__":
    unittest.main()
