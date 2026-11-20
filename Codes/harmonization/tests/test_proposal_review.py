"""Focused tests for the durable lstatus result and human-review boundary."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402


FIXTURE = HERE / "schema_fixtures" / "lstatus-routing.json"


def canonical_revision(value):
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")


def pointer(path: Path) -> dict[str, str]:
    return {"ref": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


class ProposalReviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "attempt-1"
        self.root.mkdir()
        self.proposal = json.loads(FIXTURE.read_text(encoding="utf-8"))
        write_json(self.root / "task.json", {
            "schema_version": "1.0", "variable": "lstatus",
            "attempt_id": "attempt-1",
        })
        write_json(self.root / "proposal.json", self.proposal)
        write_json(self.root / "acceptance.json", {
            "schema_version": "1.0",
            "status": "accepted",
            "variable": "lstatus",
            "proposal": pointer(self.root / "proposal.json"),
            "validation": {"schema_valid": True, "references_valid": True},
            "accepted_at_utc": "2026-09-29T12:00:00+00:00",
        })

    def tearDown(self):
        self.temporary.cleanup()

    def checked(self, status="pass", values=None):
        if values is None:
            values = [1, 1, 2, 3, None]
        findings = [
            {
                "check": "mapping",
                "status": "pass",
                "message": "The saved result matches the declared routes.",
                "metrics": {"affected_rows": 0},
            }
        ]
        summary = {"pass": 1}
        if status != "pass":
            # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2,
            # "if little to no value, please just remove". R1:
            # routing_incomplete is gone, so the synthetic finding uses a
            # kept check name.
            findings.append({
                "check": "eligible_coverage",
                "status": status,
                "message": "One route still needs a person to review it.",
                "metrics": {"affected_rows": 1},
            })
            summary[status] = 1
        report = {
            "checker_version": 1,
            "variable": "lstatus",
            "scope": "active",
            "status": status,
            "approved": False,
            "rows": len(values),
            "summary": summary,
            "findings": findings,
            "limits": "Synthetic aggregate report.",
        }
        prepared = runtime.PreparedProposal(
            proposal=self.proposal,
            validation={"schema_valid": True, "references_valid": True},
            rendered_block="*<_lstatus_>\ngen byte lstatus = .\n*</_lstatus_>\n",
            proposal_revision=canonical_revision(self.proposal),
        )
        execution = runtime.ExecutionResult(
            after={
                "respondent_id": ["SECRET-001", "SECRET-002", "SECRET-003",
                                  "SECRET-004", "SECRET-005"],
                "lstatus": values,
            },
            result_revision="d" * 64,
        )
        return runtime.CheckedProposal(
            prepared=prepared,
            execution=execution,
            report=report,
            checker_status=status,
            checker_report_revision=canonical_revision(report),
            result_revision=execution.result_revision,
        )

    @staticmethod
    def screen(*answers):
        lines = []
        held = iter(answers)

        def ask(prompt):
            try:
                answer = next(held)
            except StopIteration:
                raise EOFError from None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return plan_page.Screen(say=lines.append, ask=ask), lines

    def test_persisted_result_is_aggregate_only_and_restart_safe(self):
        checked = self.checked()
        state = review.persist_checked_attempt(self.root, checked)
        self.assertEqual("review", state.next_action)
        self.assertEqual(
            {"rendered-block.do", "result.json", "checker.json"},
            {name for name in (review.RENDERED_BLOCK, review.RESULT_RECORD,
                              review.CHECKER_RECORD)
             if (self.root / name).is_file()},
        )
        result_text = (self.root / "result.json").read_text(encoding="utf-8")
        self.assertNotIn("SECRET-001", result_text)
        self.assertNotIn("respondent_id", result_text)
        self.assertNotIn('"after"', result_text)
        result = json.loads(result_text)
        self.assertEqual(5, result["summary"]["total_rows"])
        rows = {item["label"]: item["rows"]
                for item in result["summary"]["distribution"]}
        self.assertEqual({
            "Employed": 2,
            "Unemployed": 1,
            "Outside the labor force": 1,
            "Missing": 1,
        }, rows)
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        review.persist_checked_attempt(self.root, checked)
        self.assertEqual(before,
                         {path.name: path.read_bytes() for path in self.root.iterdir()})

    def test_execution_diagnostics_are_persisted_validated_and_rendered(self):
        display = {
            "route_counts": [
                {"index": 1, "assigned_value": 1, "count": 2},
                {"index": 2, "assigned_value": 2, "count": 1},
            ],
            "out_of_scope_rows": 3,
            "scope_unknown_rows": 0,
            "unresolved_route_rows": 1,
            "no_true_route_rows": 0,
            "unmapped_rows": 2,
        }
        review.persist_checked_attempt(
            self.root, self.checked(), execution_display=display
        )
        result = json.loads((self.root / review.RESULT_RECORD).read_text())
        self.assertEqual({
            "route_counts": [
                {"route": 1, "assigned_value": 1,
                 "label": "Employed", "rows": 2},
                {"route": 2, "assigned_value": 2,
                 "label": "Unemployed", "rows": 1},
            ],
            "out_of_scope_rows": 3,
            "scope_unknown_rows": 0,
            "unresolved_route_rows": 1,
            "no_true_route_rows": 0,
            "unmapped_rows": 2,
            "labor_age_gate": {
                "status": "pending_dependencies",
                "rows_set_missing": 0,
            },
        }, result["diagnostics"])

        screen, lines = self.screen()
        review.render_review(screen, self.root)
        rendered = "\n".join(lines)
        # CHANGED (2026-09-29, card): the owner asked, "I want to see that
        # route result and people table in the powershell console, along
        # with the exact do file code that you had there".
        # C2: NUMBERS shows the route table in place of the route-rows line
        # and the outside line. The row unit is person, so the count column
        # is "people".
        # CHANGED (2026-10-08, the GLD column of the route table): each row
        # shows the GLD value after the result, and the header names "GLD
        # lstatus". The rows whose people get no value show ". missing". Owner,
        # 2026-10-08: "tehre is the route in numbers, but we need to also show
        # how this maps to the GLD variable", and "Yes".
        flat = [" ".join(line.split()) for line in lines]
        for row in ("route result GLD lstatus people", "1 employed 1 Employed 2",
                    "2 unemployed 2 Unemployed 1",
                    "- outside the universe . missing 3", "- no route fits . missing 0",
                    "- could not be decided . missing 1"):
            self.assertIn(row, flat)
        self.assertNotIn("route rows", rendered)
        self.assertNotIn("outside the labor universe", rendered)
        self.assertIn("Observed source code was not mapped", rendered)

        result["diagnostics"]["row_values"] = ["SECRET-ROW-VALUE"]
        write_json(self.root / review.RESULT_RECORD, result)
        with self.assertRaisesRegex(
            review.ProposalReviewError, "aggregate execution diagnostics"
        ):
            review._read_result(self.root)

    def test_route_state_counts_are_saved_shown_and_validated(self):
        display = {
            "route_counts": [{"index": 1, "assigned_value": 1, "count": 2}],
            "out_of_scope_rows": 0,
            "scope_unknown_rows": 0,
            "unresolved_route_rows": 1,
            "no_true_route_rows": 0,
            "unmapped_rows": 0,
            "applicable_missing_rows": 1,
            "structural_skip_rows": 3,
            "unresolved_applicability_rows": 1,
            "later_route_rows": 2,
        }
        review.persist_checked_attempt(
            self.root, self.checked("review"), execution_display=display
        )
        result = json.loads((self.root / review.RESULT_RECORD).read_text())
        names = ("applicable_missing_rows", "structural_skip_rows",
                 "unresolved_applicability_rows", "later_route_rows")
        self.assertEqual({name: display[name] for name in names},
                         {name: result["diagnostics"][name] for name in names})

        screen, lines = self.screen()
        review.render_review(screen, self.root)
        rendered = "\n".join(lines)
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R8: the card keeps two
        # route lines, "no route fits" and "a route could not be decided".
        # The other route-state counts stay in result.json (above).
        # CHANGED (2026-09-29, card): the owner asked, "I want to see that
        # route result and people table in the powershell console, along
        # with the exact do file code that you had there".
        # C2: the table row replaces the undecided flag.
        # CHANGED (2026-10-08, the GLD column of the route table): each row
        # shows the GLD value after the result, and the header names "GLD
        # lstatus". The rows whose people get no value show ". missing". Owner,
        # 2026-10-08: "tehre is the route in numbers, but we need to also show
        # how this maps to the GLD variable", and "Yes".
        flat = [" ".join(line.split()) for line in lines]
        self.assertIn("- could not be decided . missing 1", flat)
        self.assertNotIn("got no labor status", rendered)
        for removed in ("a blank answer to a question",
                        "could not be placed by a skip rule",
                        "skipped a question", "from a later route"):
            self.assertNotIn(removed, " ".join(rendered.split()))

        for bad in (-1, True, "2"):
            with self.subTest(bad=bad):
                result["diagnostics"]["later_route_rows"] = bad
                write_json(self.root / review.RESULT_RECORD, result)
                with self.assertRaisesRegex(
                    review.ProposalReviewError, "aggregate execution diagnostics"
                ):
                    review._read_result(self.root)

    def test_partial_result_shows_its_remainder_and_a_approves(self):
        self.assertEqual("partial", self.proposal["status"])
        display = {"unresolved_route_rows": 2, "no_true_route_rows": 1}
        review.persist_checked_attempt(
            self.root, self.checked("review"), execution_display=display
        )
        # CHANGED (2026-10-01, B4b item 15): the test asserted that "a" then
        # "no" saved no decision, because the "Type reviewed" prompt refused
        # the answer. It now asserts that "a" approves the partial review
        # result at once, with the acknowledgement in approval.json, and that
        # no prompt asks for "reviewed". Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that"; the spec:
        # "The "Type reviewed" prompt goes away." The partial line stays.
        screen, lines = self.screen("approve")
        decision = review.review_attempt(self.root, screen=screen)
        rendered = "\n".join(lines)
        # CHANGED (2026-09-29, card keys): the owner's wording of the
        # partial line.
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words with one space between two words. It
        # read the screen text, where the flag was on one line. Owner,
        # 2026-11-04: "Need more white space in that card. Its all packed
        # text."
        self.assertIn("Partial result: 3 people have no labor status, because "
                      "no route supports them", " ".join(rendered.split()))
        self.assertIn("never approved automatically", rendered)
        self.assertEqual("approve", decision.decision)
        approval = json.loads((self.root / review.APPROVAL_RECORD).read_text())
        self.assertTrue(approval["review_acknowledged"])
        self.assertFalse(any(line.startswith("Type reviewed") for line in lines))

    def test_a_proposed_result_has_no_partial_line(self):
        self.proposal["status"] = "proposed"
        write_json(self.root / "proposal.json", self.proposal)
        acceptance = json.loads((self.root / "acceptance.json").read_text())
        acceptance["proposal"] = pointer(self.root / "proposal.json")
        write_json(self.root / "acceptance.json", acceptance)
        review.persist_checked_attempt(
            self.root, self.checked("review"),
            execution_display={"unresolved_route_rows": 2},
        )
        screen, lines = self.screen()
        review.render_review(screen, self.root)
        # CHANGED (2026-09-29, card keys): the partial line is new wording.
        self.assertNotIn("Partial result", "\n".join(lines))

    def test_map_shows_only_the_codes_that_need_attention(self):
        """Added (2026-09-29, card keys): a clear label difference and a
        stored code with no questionnaire option; agreeing labels stay out."""
        screen, _ = self.screen()
        self.proposal["sources"][0]["missing_codes"] = [99]
        labels = {"q1": {"1": "yes.", "2": "Own account", "99": ""},
                  "q2": {"1": "Yes", "2": "No"}}
        with mock.patch.object(review, "_dataset_labels", return_value=labels):
            rows = review._map_lines(screen, self.proposal, self.root)
        self.assertEqual([
            "source variable (question)   stored              answer",
            'q1 (Q1)                      2 "Own account"     2 (No)   flag labels '
            "differ",
            "q1 (Q1)                      99  no label        no questionnaire "
            "option: treated as",
            " " * 49 + "missing (declared by the agent)",
        ], rows)
        with mock.patch.object(review, "_dataset_labels",
                               return_value={"q1": {"1": "Yes", "2": "no"}}):
            self.assertEqual(
                ["Every stored label agrees with the questionnaire."],
                review._map_lines(screen, self.proposal, self.root))

    def test_long_cells_wrap_and_the_gld_map_stays_on_the_first_line(self):
        """Added (2026-09-29, card keys): the owner's table layout."""
        lines = review._table_lines((
            "(seeking == 1 | seeking == 2 | seeking == 3) & available == 1",
            "Seeking work in the last 30 days and available to start within "
            "two weeks", "lstatus == 2"), review._DATA_WIDTHS, "2")
        self.assertEqual([
            "2  (seeking == 1 | seeking    Seeking work in the last 30   "
            "lstatus == 2",
            "     == 2 | seeking == 3) &     days and available to",
            "     available == 1             start within two weeks",
        ], lines)
        # The card adds 13 columns before a table line: 88 in all.
        self.assertTrue(all(len(line) <= 75 for line in lines))

    # Added (2026-09-29, data logic): the card follows the owner's split of
    # the questionnaire logic and the data logic.

    @staticmethod
    def numeric_profile():
        return [{"variable": name, "kind": "numeric", "status": "enumerated",
                 "withheld_reason": None,
                 "values": [{"raw_value": "1.0", "effective_value_label": "Yes"},
                            {"raw_value": "2.0", "effective_value_label": "No"}]}
                for name in ("q1", "q2")]

    def test_a_numeric_profile_code_matches_its_binding_code(self):
        screen, _ = self.screen()
        with mock.patch.object(review, "_profile_columns",
                               return_value=self.numeric_profile()):
            rows = review._map_lines(screen, self.proposal, self.root)
            legend = review._codes_lines(screen, self.proposal, [("q1", 1)],
                                         self.root)
        self.assertEqual(["Every stored label agrees with the questionnaire."], rows)
        self.assertEqual(["codes used", "q1", "  1 = Yes", "  2 = No"], legend)
        self.assertEqual("1", review._stored_key("1.0", "numeric"))
        self.assertEqual("97", review._stored_key(97.0))
        self.assertEqual("1.5", review._stored_key("1.50", "numeric"))
        self.assertEqual('"1.0"', review._stored_key("1.0", "string"))

    def test_the_chain_shows_the_questionnaire_logic(self):
        screen, _ = self.screen()
        route = self.proposal["construction"]["routes"][0]
        route["when"] = {"input": {"source_id": "q1"}, "operator": "eq", "value": 1}
        text = "\n".join(review._question_lines(
            screen, self.proposal["construction"], self.proposal))
        self.assertIn('Q1 "Did you work on your farm', text)
        self.assertNotIn("not stated", text)
        # A proposal without the questionnaire logic falls back to the data
        # logic, which cannot be written in questionnaire terms here.
        del route["questionnaire_when"]
        text = "\n".join(review._question_lines(
            screen, self.proposal["construction"], self.proposal))
        self.assertIn("not stated", text)

    def test_the_data_table_names_each_substitution(self):
        screen, _ = self.screen()
        self.proposal["sources"].append(
            {"id": "emp", "kind": "provided_classification", "missing_codes": []})
        route = self.proposal["construction"]["routes"][0]
        route["substitutes"] = [
            {"questions": ["Q2"], "kind": "proxy", "source_ids": ["q2"],
             "reason": "SECRET REASON TEXT"},
            {"questions": ["Q1"], "kind": "provided", "source_ids": ["emp"],
             "reason": "SECRET REASON TEXT"},
        ]
        lines = review._logic_lines(screen, self.proposal["construction"],
                                    self.proposal)
        self.assertNotIn("SECRET REASON TEXT", "\n".join(lines))
        # CHANGED (2026-10-26, screen layout): the words of the agent stand
        # under the GLD value of the route (the LOGIC mockup), and a line has
        # at most 84 columns. It was the column "interpretation" of the data
        # table, 30 wide, and a line of 75 columns at most.
        self.assertTrue(all(len(line) <= review.LOGIC_WIDTH for line in lines))
        start = lines.index("1   lstatus = 1")
        self.assertTrue(lines[start + 1].startswith(
            "    proxy for Q2: q2. provided: emp. One synthetic"), lines[start + 1])

    def comparison_checker(self, employed=0):
        metrics = {
            "sources": ["emp", "unemp", "olf"],
            "alignment_origin": {"emp": "proposal", "unemp": "proposal",
                                 "olf": "proposal"},
            "compared_rows": 70816, "agree_rows": 70816 - employed,
            "disagree_rows": employed,
            "disagreements_by_group": {"employed": employed, "unemployed": 0,
                                       "outside": 0, "missing": 0},
            "conflict_rows": 0, "crosstab": [],
            "maximum_disagreements_per_group": 10,
        }
        return {"report": {"findings": [{
            "check": "provided_comparison",
            "status": "fail" if employed > 10 else "pass",
            "message": "Compared by code.", "metrics": metrics}]}}

    def test_numbers_show_the_comparison_with_the_provided_variables(self):
        screen, _ = self.screen()
        # CHANGED (2026-09-30, universe rule): the summary holds its Missing
        # row, so its counts add up. The universe block gives a fail line
        # for counts that do not add up, and this test checks that the
        # comparison alone gives no fail line.
        result = {"summary": {"total_rows": 70816, "distribution": [
            {"code": None, "label": "Missing", "rows": 70816, "percent": 100.0}],
            "unexpected_rows": 0}, "diagnostics": {}}
        lines = review._number_lines(screen, self.proposal, result,
                                     self.comparison_checker())
        text = " ".join(" ".join(lines).split())
        # CHANGED (2026-10-02, one fact a line): one fact a line, in place of
        # "compared with emp, unemp, olf: 70,816 agree, 0 disagree (employed
        # 0, unemployed 0, outside 0, missing 0)" on one line. Owner,
        # 2026-10-02: "Card universe line two lines yes". The names and
        # every count stay.
        self.assertIn("\n".join([
            "compared with  emp, unemp, olf", "agree          70,816",
            "disagree       0", "  employed     0", "  unemployed   0",
            "  outside      0", "  missing      0"]), "\n".join(lines))
        self.assertNotIn("agree by construction", text)
        self.assertFalse(any(line.startswith(screen.marks["fail"]) for line in lines))

        self.proposal["sources"].append(
            {"id": "emp", "kind": "provided_classification", "missing_codes": []})
        self.proposal["construction"]["routes"][0]["when"] = {
            "input": {"source_id": "emp"}, "operator": "eq", "value": 1}
        lines = review._number_lines(screen, self.proposal, result,
                                     self.comparison_checker(11))
        text = " ".join(" ".join(lines).split())
        # CHANGED (2026-10-02, one fact a line): the counts are fact lines,
        # in place of "70,805 agree, 11 disagree (employed 11,". The lines
        # after the marked first line keep an indent of 2.
        self.assertIn("\n".join(["  agree          70,805", "  disagree       11",
                                 "    employed     11"]), "\n".join(lines))
        self.assertIn("(routes that use a provided variable agree by construction)",
                      text)
        self.assertTrue(any(line.startswith(screen.marks["fail"]) for line in lines))
        self.assertTrue(all(len(line) <= 88 for line in lines))

    def test_the_notes_hold_limits_and_own_use_only(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R11: the compare line is
        # gone. NUMBERS shows the comparison.
        self.proposal["preserve_and_compare"]["preserved_names"] = [
            {"source_id": "emp", "name": "lstatus_src_emp"}]
        text = " ".join(review._note_lines(self.proposal))
        self.assertNotIn("compare:", text)
        self.assertNotIn("not calculated", text)
        self.assertIn("limit: ", text)
        self.assertIn("Own-use production: ", text)

    def test_a_failing_comparison_reaches_the_revision_context(self):
        checked = self.checked("fail")
        finding = self.comparison_checker(11)["report"]["findings"][0]
        report = dict(checked.report)
        report["findings"] = [*report["findings"], finding]
        report["summary"] = {"pass": 1, "fail": 2}
        checked = replace(checked, report=report,
                          checker_report_revision=canonical_revision(report))
        review.persist_checked_attempt(self.root, checked)
        context = review.revision_context(self.root)
        self.assertEqual([{"status": "fail", "metrics": finding["metrics"]}],
                         context["provided_comparison"])
        self.assertNotIn("SECRET", json.dumps(context))

    def test_equal_route_counts_get_no_guess(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R9: the guess that equal
        # counts are the same people is gone.
        display = {"no_true_route_rows": 4, "applicable_missing_rows": 4,
                   "unresolved_applicability_rows": 4}
        review.persist_checked_attempt(
            self.root, self.checked("review"), execution_display=display
        )
        screen, lines = self.screen()
        review.render_review(screen, self.root)
        rendered = " ".join(line.strip() for line in lines)
        # CHANGED (2026-09-29, card): the owner asked, "I want to see that
        # route result and people table in the powershell console, along
        # with the exact do file code that you had there".
        # C2: the table row replaces the no-route flag.
        # CHANGED (2026-10-08, the GLD column of the route table): each row
        # shows the GLD value after the result, and the header names "GLD
        # lstatus". The rows whose people get no value show ". missing". Owner,
        # 2026-10-08: "tehre is the route in numbers, but we need to also show
        # how this maps to the GLD variable", and "Yes".
        self.assertIn("- no route fits . missing 4",
                      [" ".join(line.split()) for line in lines])
        self.assertNotIn("got no labor status", rendered)
        self.assertNotIn("probably the same", rendered)
        self.assertNotIn("Check that UNIVERSE states who was asked", rendered)
        self.assertTrue(all(len(line) <= 99 for line in lines))

    def test_local_failure_receipt_is_immutable_and_value_free(self):
        secret = "SECRET respondent=42\n\x1b[31mprivate"
        state = review.persist_failed_attempt(
            self.root,
            stage="execution",
            error=RuntimeError(secret),
            failed_at_utc="2026-09-29T12:04:00+00:00",
        )
        self.assertEqual("failure_review", state.next_action)
        self.assertEqual("execution", state.failure_stage)
        self.assertFalse((self.root / review.RENDERED_BLOCK).exists())
        self.assertFalse((self.root / review.RESULT_RECORD).exists())
        self.assertFalse((self.root / review.CHECKER_RECORD).exists())

        failure_path = self.root / review.LOCAL_FAILURE_RECORD
        original = failure_path.read_bytes()
        text = original.decode("utf-8")
        self.assertNotIn("SECRET", text)
        self.assertNotIn("respondent", text)
        self.assertNotIn("private", text)
        failure = json.loads(text)
        self.assertEqual("execution", failure["stage"])
        self.assertEqual("RuntimeError", failure["error_type"])
        self.assertEqual(
            {"schema_version", "variable", "status", "stage", "error_type",
             "error_code", "safe_explanation", "failed_at_utc", "proposal",
             "acceptance"},
            set(failure),
        )

        resumed = review.persist_failed_attempt(
            self.root, stage="execution", error=RuntimeError("another message")
        )
        self.assertEqual("failure_review", resumed.next_action)
        self.assertEqual(original, failure_path.read_bytes())
        with self.assertRaisesRegex(
            review.ProposalReviewError, "another local failure"
        ):
            review.persist_failed_attempt(
                self.root, stage="check", error=ValueError("different")
            )

    def test_failed_attempt_never_approves_and_saves_stage_aware_retry(self):
        secret = "SECRET value 9001"
        review.persist_failed_attempt(
            self.root,
            stage="check",
            error=LookupError(secret),
            failed_at_utc="2026-09-29T12:05:00+00:00",
        )
        with self.assertRaisesRegex(
            review.ProposalReviewError, "cannot be approved"
        ):
            review.save_approval(self.root)
        # CHANGED (2026-09-29, card keys): [s] asks for the note, and an
        # empty note returns to the keys.
        screen, lines = self.screen(
            "approve", "s", "", "s", "revise the cited routing"
        )
        decision = review.review_failed_attempt(self.root, screen=screen)
        self.assertEqual("retry", decision.decision)
        self.assertIn("Local validation feedback:", decision.instructions)
        self.assertIn("revise the cited routing", decision.instructions)
        self.assertFalse((self.root / review.APPROVAL_RECORD).exists())
        retry = json.loads((self.root / review.RETRY_RECORD).read_text())
        self.assertEqual("check", retry["failure_stage"])
        self.assertEqual(
            "A local post-proposal step failed. Review the proposal structure "
            "and the trusted inputs for this stage before starting another "
            "model attempt.",
            retry["automatic_feedback"],
        )
        self.assertEqual(review.LOCAL_FAILURE_RECORD, retry["failure"]["ref"])
        self.assertNotIn("rendered_block", retry)
        self.assertNotIn("result", retry)
        self.assertNotIn("checker", retry)
        output = "\n".join(lines)
        self.assertIn("Exception type: LookupError", output)
        self.assertIn("Reason code: local_check_failed", output)
        self.assertIn("Stage: check", output)
        self.assertIn("[s] spawn agent (billable)   [k] skip", output)
        self.assertNotIn("[a]", output)
        self.assertIn("cannot be approved", output)
        self.assertNotIn(secret, output)
        state = review.inspect_attempt(self.root)
        self.assertEqual(("complete", "retry", "check"),
                         (state.next_action, state.decision,
                          state.failure_stage))

    def test_failed_attempt_retry_feedback_must_fit_the_model_limit(self):
        # CHANGED (2026-10-27, the card agent marks): the note and the
        # feedback of a failed attempt have no length cap. The test asserted
        # that a note of 4,000 characters plus the automatic feedback was
        # refused and saved nothing. It now asserts that the note is saved
        # whole and that the feedback holds it whole. A blank note is still
        # refused. Owner, 2026-10-26: "Don't add a check on what I'm saying."
        review.persist_failed_attempt(
            self.root,
            stage="execution",
            error=RuntimeError("hidden runtime detail"),
        )

        path = review.save_retry(self.root, "x" * 4000)
        record = json.loads(path.read_text())
        self.assertEqual("x" * 4000, record["instructions"])
        state = review.inspect_attempt(self.root)
        decision = review.review_failed_attempt(self.root, screen=self.screen()[0])
        self.assertEqual("retry", state.decision)
        self.assertTrue(decision.instructions.endswith("Human review: " + "x" * 4000))
        self.assertNotIn("hidden runtime detail", decision.instructions)
        with self.assertRaises(review.ProposalReviewError):
            review.save_retry(self.root, "   ")

    def test_failed_attempt_skip_reopens_the_same_safe_screen(self):
        secret = "SECRET persistence detail"
        review.persist_failed_attempt(
            self.root,
            stage="persistence",
            error=OSError(secret),
            failed_at_utc="2026-09-29T12:06:00+00:00",
        )
        first_screen, first_lines = self.screen("skip for now")
        decision = review.review_failed_attempt(self.root, screen=first_screen)
        self.assertEqual("skip", decision.decision)
        state = review.inspect_attempt(self.root)
        self.assertEqual(("failure_review", "skip", "persistence"),
                         (state.next_action, state.decision,
                          state.failure_stage))
        skip = json.loads((self.root / review.SKIP_RECORD).read_text())
        self.assertEqual("persistence", skip["failure_stage"])
        self.assertEqual(review.LOCAL_FAILURE_RECORD, skip["failure"]["ref"])
        self.assertNotIn("rendered_block", skip)
        self.assertNotIn("result", skip)
        self.assertNotIn("checker", skip)

        restart_screen, restart_lines = self.screen()
        restarted = review.review_failed_attempt(self.root, screen=restart_screen)
        self.assertEqual("none", restarted.decision)
        for expected in (
            "local failure", "Stage: persistence", "Exception type: OSError",
            "Approval is unavailable",
        ):
            self.assertIn(expected, "\n".join(first_lines))
            self.assertIn(expected, "\n".join(restart_lines))
        self.assertNotIn(secret, "\n".join(first_lines + restart_lines))

    def test_a_different_checked_result_cannot_replace_an_attempt(self):
        checked = self.checked()
        review.persist_checked_attempt(self.root, checked)
        changed_prepared = replace(
            checked.prepared,
            rendered_block="*<_lstatus_>\ngen byte lstatus = 1\n*</_lstatus_>\n",
        )
        changed = replace(checked, prepared=changed_prepared)
        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "different content"):
            review.persist_checked_attempt(self.root, changed)
        self.assertEqual(checked.prepared.rendered_block,
                         (self.root / review.RENDERED_BLOCK).read_text())

    # Added (2026-10-28, resume gap): a run that stopped between two saved
    # files of one attempt goes on with the saved block. (C) marks an
    # assertion that a check catches the fault, (W) an assertion that
    # correct work gets through. Every block here is invented.
    SAVED_BLOCK = "*<_lstatus_>\n* an invented block of an earlier render\n*</_lstatus_>\n"

    def changed_render(self, checked, block="*<_lstatus_>\ngen byte lstatus = 1\n*</_lstatus_>\n",
                       note=None):
        return replace(checked, prepared=replace(checked.prepared, rendered_block=block,
                                                 render_note=note))

    def test_a_resume_after_the_block_goes_on_with_the_saved_block(self):
        (self.root / review.RENDERED_BLOCK).write_text(self.SAVED_BLOCK, encoding="utf-8")
        self.assertEqual("result", review.next_resume_action(self.root))
        checked = self.checked()
        self.assertNotEqual(self.SAVED_BLOCK, checked.prepared.rendered_block)
        # (W) The new render differs, and the attempt goes on: the saved
        # block stays, and result.json and checker.json are written.
        state = review.persist_checked_attempt(self.root, checked)
        self.assertEqual("review", state.next_action)
        self.assertEqual(self.SAVED_BLOCK,
                         (self.root / review.RENDERED_BLOCK).read_text(encoding="utf-8"))
        result = json.loads((self.root / review.RESULT_RECORD).read_text())
        self.assertEqual(pointer(self.root / review.RENDERED_BLOCK), result["rendered_block"])
        self.assertNotIn("render_note", result)
        self.assertTrue((self.root / review.CHECKER_RECORD).is_file())

    def test_a_resume_between_the_result_and_the_checker_record_goes_on(self):
        checked = self.checked()
        review.persist_checked_attempt(self.root, checked)
        result = (self.root / review.RESULT_RECORD).read_bytes()
        (self.root / review.CHECKER_RECORD).unlink()
        self.assertEqual("checker", review.next_resume_action(self.root))
        # (W) A new render with other bytes writes only the missing
        # checker.json, and result.json keeps its bytes.
        state = review.persist_checked_attempt(self.root, self.changed_render(checked))
        self.assertEqual("review", state.next_action)
        self.assertEqual(result, (self.root / review.RESULT_RECORD).read_bytes())
        self.assertEqual(checked.prepared.rendered_block,
                         (self.root / review.RENDERED_BLOCK).read_text())

    def test_the_render_note_comes_from_the_saved_block(self):
        saved = "* The Stata template cannot write this proposal: an invented reason.\n"
        (self.root / review.RENDERED_BLOCK).write_text(saved, encoding="utf-8")
        review.persist_checked_attempt(self.root, self.checked())
        result = json.loads((self.root / review.RESULT_RECORD).read_text())
        # (W) The saved block could not be written, so result.json says so,
        # although the new render wrote a block.
        self.assertEqual("The Stata template cannot write this proposal (an invented "
                         "reason). The numbers come from the Python executor.",
                         result["render_note"])
        # (C) A saved block of Stata lines and a new render with a note: the
        # note of the new render does not describe the saved block.
        other = self.root.parent / "attempt-2"
        other.mkdir()
        for name in ("task.json", "proposal.json", "acceptance.json"):
            (other / name).write_bytes((self.root / name).read_bytes())
        (other / review.RENDERED_BLOCK).write_text(self.SAVED_BLOCK, encoding="utf-8")
        review.persist_checked_attempt(other, self.changed_render(
            self.checked(), block=saved, note="An invented note of the new render."))
        self.assertNotIn("render_note",
                         json.loads((other / review.RESULT_RECORD).read_text()))

    def test_a_saved_block_that_cannot_be_read_stays_a_refusal(self):
        for content in (b"\xff\xfe not text", b"", b"  \n"):
            with self.subTest(content=content):
                (self.root / review.RENDERED_BLOCK).write_bytes(content)
                # (C) The refusal has a plain reason, and no later file is
                # written.
                with self.assertRaises(review.ProposalReviewError) as raised:
                    review.persist_checked_attempt(self.root, self.checked())
                self.assertEqual(review.SAVED_BLOCK_UNREADABLE, str(raised.exception))
                self.assertFalse((self.root / review.RESULT_RECORD).exists())
                self.assertFalse((self.root / review.CHECKER_RECORD).exists())

    def test_resume_helper_reports_each_durable_boundary(self):
        empty = self.root.parent / "empty"
        empty.mkdir()
        self.assertEqual("proposal", review.next_resume_action(empty))

        proposed = self.root.parent / "proposed"
        proposed.mkdir()
        write_json(proposed / "proposal.json", self.proposal)
        self.assertEqual("acceptance", review.next_resume_action(proposed))

        self.assertEqual("execution", review.next_resume_action(self.root))
        (self.root / review.RENDERED_BLOCK).write_text("trusted block\n")
        self.assertEqual("result", review.next_resume_action(self.root))

        # A complete persisted run advances to the review boundary.
        other = self.root.parent / "complete"
        other.mkdir()
        write_json(other / "proposal.json", self.proposal)
        write_json(other / "acceptance.json", {
            "status": "accepted", "variable": "lstatus",
            "proposal": pointer(other / "proposal.json"),
        })
        review.persist_checked_attempt(other, self.checked())
        self.assertEqual("review", review.next_resume_action(other))
        review.save_skip(other, decided_at_utc="2026-09-29T12:01:00+00:00")
        state = review.inspect_attempt(other)
        self.assertEqual(("review", "skip"),
                         (state.next_action, state.decision))

    def test_skip_for_now_can_be_revisited_and_approved_without_rerunning(self):
        review.persist_checked_attempt(self.root, self.checked())
        review.save_skip(
            self.root, decided_at_utc="2026-09-29T12:01:00+00:00"
        )
        screen, lines = self.screen("approve")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("approve", decision.decision)
        self.assertTrue((self.root / "skip.json").is_file())
        self.assertTrue((self.root / "approval.json").is_file())
        self.assertEqual("complete", review.inspect_attempt(self.root).next_action)
        # CHANGED (2026-09-29, lstatus MVP): the card has no "agent
        # proposal" rule. Its first block is WHAT.
        self.assertTrue(any(line.startswith("WHAT") for line in lines))

    def test_pass_screen_prints_result_and_saves_approval(self):
        review.persist_checked_attempt(self.root, self.checked())
        screen, lines = self.screen("approve")
        with mock.patch.object(runtime, "approve_result",
                               wraps=runtime.approve_result) as promote:
            decision = review.review_attempt(self.root, screen=screen)
        promote.assert_called_once()
        self.assertEqual("approve", decision.decision)
        self.assertTrue((self.root / "approval.json").is_file())
        text = "\n".join(lines)
        # CHANGED (2026-10-02, card titles): the survey box, then the title
        # "Labour (LS) 2/3 - lstatus". The title was "GLD HARMONIZATION -
        # SYNTHETIC_SCHEMA_EXAMPLE - labor status". Owner, 2026-10-02: "can
        # we remove GLD HARMONIZATIOn GHA 2025 QLFS in every variable?".
        self.assertIn("GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE", lines)
        self.assertIn("Labour (LS) 2/3 - lstatus", lines)
        self.assertNotIn("labor status", text.split("WHAT", 1)[0])
        self.assertIn("Employed", text)
        self.assertIn("2   40.0%", text)
        # CHANGED (2026-09-29, lstatus MVP): the review is the card of the
        # earlier console schema. Each block prints its facts once. The
        # Stata block, the paths, the schema constants and the evidence ids
        # stay in the saved files, and the key "code" prints the Stata block.
        self.assertIn("Q1", text)
        # CHANGED (2026-10-01, B4b item 15): the labels had CHECKER. The card
        # has no CHECKER block now. Owner, 2026-10-01: "Can we also remove
        # the checker in the output? we dont need that".
        # CHANGED (2026-10-04, lstatus fix A3, F25): UNIVERSE left the list
        # of the blocks that the card shows, and it joined the blocks that
        # it does not show. Its facts are in NUMBERS (the universe and the
        # labor-age rule) and in LOGIC (the recall period). Owner,
        # 2026-10-04: "yes" to "remove the UNIVERSE block".
        for block in ("WHAT", "SOURCE", "LOGIC", "MAP",
                      "NUMBERS", "NOTES"):
            self.assertTrue(any(line.startswith(block) for line in lines),
                            block)
        self.assertFalse(any(line.startswith("CHECKER") for line in lines))
        self.assertFalse(any(line.startswith("UNIVERSE") for line in lines))
        self.assertIn("proposal: partial", text)
        # CHANGED (2026-10-08, card no cuts): the SOURCE question was cut at
        # 35 characters, 'Q1 "Did you work on your farm fo...'. Now it wraps
        # at its words in the question column, and the page stays on the
        # first line. Owner, 2026-10-08, on the mockup: "Yes tahts
        # perfect!", and "we don't like trunctation.... dont put ...".
        self.assertIn('Q1 "Did you work on your farm for   1\n' + " " * 43
                      + 'at least one hour?"', text)
        self.assertNotIn('Q1 "Did you work on your farm fo...', text)
        # CHANGED (2026-09-29, card keys): LOGIC has two tables of the same
        # routes: the questionnaire chain with its conclusion, and the
        # Stata-like data condition with the agent's interpretation and the
        # GLD map. MAP shows only the codes that need attention; this
        # fixture has no saved labels.
        # The route number matches in the two tables, and one blank line
        # separates two rows.
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. Each route starts after a blank line with its
        # number and its result in bold; the condition is a bullet under it,
        # with "then" in place of the arrow and the whole wording of the
        # first mention of a question (no "..."). The data part has the same
        # layout: the GLD value, the words of the agent under it, and the
        # condition as a bullet. The tables with the columns "conclusion",
        # "interpretation" and "GLD map" are gone. Owner, 2026-10-26: "use
        # bullet points or whatever ... and add white space".
        pad = " " * 11
        # CHANGED (2026-11-04, card spacing): the questionnaire route wraps at
        # 72 columns (review.LOGIC_WIDTH, was 84), so "then Q2" starts the
        # next line. The words are the same. It was 'Yes, then Q2 "Was' at
        # the end of the line. Owner, 2026-11-04: "Need more white space in
        # that card. Its all packed text."
        self.assertIn(f"LOGIC      questionnaire\n{pad}\n{pad}1   employed (1)\n"
                      f'{pad}      * Q1 "Did you work on your farm for at least one '
                      f'hour?" = Yes,\n{pad}        then Q2 "Was production mainly for '
                      f'sale?" = Yes\n', text)
        self.assertIn(f"\n{pad}\n{pad}otherwise   no labor status\n", text)
        self.assertIn(f"\n{pad}data\n{pad}\n{pad}1   lstatus = 1\n{pad}    One synthetic "
                      f"employment path requiring work and market orientation.\n"
                      f"{pad}      * q1 == 1 & q2 == 1\n", text)
        # CHANGED (2026-11-14, lstatus residual): code gives 3 after the
        # routes, so the residual comes before "otherwise", and the people
        # with no value have a blank age or an age below minlaborage.
        self.assertIn(f"{pad}residual   lstatus = 3\n", text)
        self.assertIn(f"{pad}otherwise   lstatus = .\n{pad}    The age is blank or "
                      "below minlaborage.\n", text)
        # CHANGED (2026-09-29, card keys): the legend has one block per
        # source variable: its name, then its codes two spaces in, and one
        # blank line between two variables. This fixture has no saved
        # profile, so the legend lists the codes that the conditions use,
        # and the questionnaire answer explains a code.
        pad = " " * 11
        self.assertIn(f"\n{pad}codes used\n{pad}q1\n{pad}  1 = Yes (questionnaire)"
                      f"\n{pad}\n{pad}q2\n{pad}  1 = Yes (questionnaire)\n", text)
        profile = [
            {"variable": "q1", "status": "enumerated", "withheld_reason": None,
             "values": [{"raw_value": code, "effective_value_label":
                         "Yes" if code == 1 else ""} for code in range(14, 0, -1)]},
            {"variable": "q2", "status": "withheld",
             "withheld_reason": "more_than_40_distinct_values", "values": []},
        ]
        with mock.patch.object(review, "_profile_columns", return_value=profile):
            legend = review._codes_lines(screen, self.proposal,
                                         [("q1", 1), ("q2", 1)], self.root)
        # CHANGED (2026-10-08, card no cuts): the 14 codes of q1 all show.
        # Before, the legend showed 12 and "(2 more codes in the profile)".
        # The limit is 50 now (test_card_no_cuts.py tests 51 codes). Owner,
        # 2026-10-08: "lets show all the codes per variable and maybe we
        # should add whites space. so up the limit is up to 50 codes".
        self.assertEqual(["codes used", "q1", "  1 = Yes",
                          "  2 = No (questionnaire)",
                          *[f"  {code} = no label" for code in range(3, 15)],
                          "",
                          "q2", "  codes not listed (more than 40 distinct values)"],
                         legend)
        self.assertIn("The dataset labels could not be read. The full map is in "
                      "proposal.json.", text)
        self.assertIn("Other employment and unemployment paths omitted", text)
        # CHANGED (2026-10-26, screen layout): the note is a bullet, and its
        # tag of two words is followed by two spaces with no colon (the
        # NOTES mockup). It was "Own-use production:".
        self.assertIn("* Own-use production  Own-use work alone", text)
        self.assertIn("approval applies to routing logic only", text)
        for internal in ("gen byte lstatus = .", "Proposal:", "Saved:",
                         "Employment is evaluated before unemployment",
                         "Missing responses:", "evidence"):
            self.assertNotIn(internal, text)
        self.assertIn(
            "Labor-status routing approved; the labor-age rule remains pending",
            text,
        )
        approval = json.loads((self.root / "approval.json").read_text())
        self.assertEqual("approve", approval["decision"])
        self.assertEqual(
            "lstatus_routing_pending_labor_age_rule",
            approval["approval_scope"],
        )
        self.assertEqual("routing_only", approval["identity"]["approval_scope"])
        self.assertEqual(
            "lstatus_routing_pending_labor_age_rule", decision.approval_scope
        )
        self.assertEqual("d" * 64, approval["identity"]["result_revision"])
        self.assertFalse(approval["review_acknowledged"])
        resumed = review.review_attempt(self.root, screen=self.screen()[0])
        self.assertEqual(
            "lstatus_routing_pending_labor_age_rule", resumed.approval_scope
        )
        with mock.patch.object(runtime, "approve_result",
                               wraps=runtime.approve_result) as resume_promote:
            self.assertEqual("complete", review.next_resume_action(self.root))
        resume_promote.assert_called_once()

    def test_a_review_card_approves_on_a_with_the_acknowledgement(self):
        review.persist_checked_attempt(self.root, self.checked("review"))
        # CHANGED (2026-10-01, B4b item 15): the test asserted that "approve",
        # "yes" did not save, that "reviewed" saved, that the card printed the
        # review finding once and that two "lstatus > approve" prompts ran. It
        # now asserts that "approve" saves at once with the acknowledgement,
        # that no prompt asks for "reviewed", that the card does not show the
        # review finding, and that checker.json still holds it with status
        # review (the checks still run). Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that". The approved
        # default: the review lines do not move to NOTES (CHECKER K9).
        screen, lines = self.screen("approve")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("approve", decision.decision)
        approval = json.loads((self.root / "approval.json").read_text())
        self.assertTrue(approval["review_acknowledged"])
        self.assertFalse(any("Approval was not saved" in line for line in lines))
        self.assertFalse(any(line.startswith("Type reviewed") for line in lines))
        self.assertFalse(any(
            "eligible coverage: One route still needs a person" in line
            for line in lines))
        self.assertFalse(any("Affected rows" in line for line in lines))
        self.assertTrue(any(line.startswith("ok") and "Ready for your decision"
                            in line for line in lines))
        checker = json.loads((self.root / review.CHECKER_RECORD).read_text())
        self.assertIn({"check": "eligible_coverage", "status": "review",
                       "message": "One route still needs a person to review it."},
                      [{key: finding.get(key) for key in ("check", "status", "message")}
                       for finding in checker["report"]["findings"]])
        # CHANGED (2026-09-29, card keys): the key prompt is "lstatus > ".
        self.assertEqual(1, sum(line.startswith("lstatus > approve")
                                for line in lines))

    def test_fail_cannot_approve_and_can_request_a_new_agent_attempt(self):
        review.persist_checked_attempt(self.root, self.checked("fail"))
        # CHANGED (2026-09-29, card keys): the keys of the 2026-09-21 card.
        # An empty line, an unknown text, [c] and an empty note ask again.
        screen, lines = self.screen("approve", "", "x", "c", "s", "", "s",
                                    "inspect the unemployment route")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("retry", decision.decision)
        self.assertEqual("inspect the unemployment route", decision.instructions)
        self.assertFalse((self.root / "approval.json").exists())
        retry = json.loads((self.root / "retry.json").read_text())
        self.assertEqual(decision.instructions, retry["instructions"])
        self.assertTrue(any("cannot be approved" in line for line in lines))
        # CHANGED (2026-10-26, set to missing): [m] follows [k]. Owner,
        # 2026-10-26: "a s k c and m for missing".
        self.assertIn("[s] spawn agent (billable)   [k] skip   [m] set to missing   "
                      "[c] show the harmonization code", lines)
        self.assertFalse(any("[a]" in line for line in lines))
        self.assertIn("gen byte lstatus = .", lines)
        self.assertEqual(6, sum(line.startswith("lstatus > ") for line in lines))
        self.assertIn("What should the agent change? inspect the unemployment "
                      "route", lines)

    def test_blocked_result_can_be_skipped_but_never_approved(self):
        review.persist_checked_attempt(self.root, self.checked("blocked"))
        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "cannot be approved"):
            review.save_approval(self.root)
        screen, _ = self.screen("skip")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertTrue((self.root / "skip.json").is_file())

    def test_review_accepts_the_literal_skip_for_now_shown_in_prompt(self):
        review.persist_checked_attempt(self.root, self.checked("blocked"))
        screen, _ = self.screen("skip for now")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertTrue((self.root / "skip.json").is_file())

    def test_existing_decision_resumes_without_prompting(self):
        review.persist_checked_attempt(self.root, self.checked())
        review.save_retry(
            self.root, "Use the second questionnaire route.",
            decided_at_utc="2026-09-29T12:02:00+00:00",
        )
        screen, lines = self.screen()
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("retry", decision.decision)
        self.assertEqual("Use the second questionnaire route.",
                         decision.instructions)
        self.assertEqual([], lines)

    def test_changed_artifact_and_conflicting_decision_are_refused(self):
        review.persist_checked_attempt(self.root, self.checked())
        review.save_retry(
            self.root, "Try another source.",
            decided_at_utc="2026-09-29T12:03:00+00:00",
        )
        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "already has another"):
            review.save_approval(self.root)

        result = json.loads((self.root / "result.json").read_text())
        result["summary"]["total_rows"] = 999
        write_json(self.root / "result.json", result)
        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "changed after"):
            review.inspect_attempt(self.root)

    def test_end_of_input_leaves_the_review_resumable(self):
        review.persist_checked_attempt(self.root, self.checked())
        screen, lines = self.screen()
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("none", decision.decision)
        self.assertEqual("review", review.next_resume_action(self.root))
        self.assertTrue(any("No review decision was saved" in line for line in lines))


class TheTalkFirstTests(unittest.TestCase):
    """Added (2026-11-02, the general agent): ``talk_first`` of the card
    reviews. A card that the chat of the general agent opened for a change
    starts its talk at once, as [s] does, and the keys come after it. Owner,
    2026-11-02: "lets add the general harmonizaton agent, with lots of
    capabilities, to edit do fies and go back to previous cards". Each
    attempt is the invented lstatus attempt of ProposalReviewTests."""

    def setUp(self):
        self.case = ProposalReviewTests(
            methodName="test_end_of_input_leaves_the_review_resumable")
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.root = self.case.root

    def converse(self, lines, *outcomes):
        held = list(outcomes)

        def talk(root):
            lines.append("TALK")
            return held.pop(0) if held else False

        return talk

    def test_26_talk_first_acts_as_s_once_before_the_keys(self):
        review.persist_checked_attempt(self.root, self.case.checked("pass"))
        screen, lines = self.case.screen("a")
        decision = review.review_attempt(self.root, screen=screen,
                                         converse=self.converse(lines), talk_first=True)
        self.assertEqual("approve", decision.decision)
        # (W) The talk ran once with no key question, then the keys came.
        self.assertEqual(1, lines.count("TALK"))
        self.assertEqual(["lstatus > a"], [line for line in lines
                                           if line.startswith("lstatus > ")])
        self.assertLess(lines.index("TALK"), lines.index("lstatus > a"))
        self.assertTrue(any("[a] approve" in line for line in lines[lines.index("TALK"):]))

    def test_26_a_revision_of_the_first_talk_returns_revised(self):
        review.persist_checked_attempt(self.root, self.case.checked("pass"))
        screen, lines = self.case.screen()
        decision = review.review_attempt(self.root, screen=screen,
                                         converse=self.converse(lines, True),
                                         talk_first=True)
        self.assertEqual("revised", decision.decision)
        self.assertFalse(any(line.startswith("lstatus > ") for line in lines))

    def test_26_false_and_no_talk_change_nothing(self):
        review.persist_checked_attempt(self.root, self.case.checked("pass"))
        # (C) talk_first False: the keys come first, and [s] opens the talk.
        screen, lines = self.case.screen("s", "k")
        decision = review.review_attempt(self.root, screen=screen,
                                         converse=self.converse(lines))
        self.assertEqual("skip", decision.decision)
        self.assertLess(lines.index("lstatus > s"), lines.index("TALK"))
        # (C) talk_first with no talk: the keys come first, as before.
        (self.root / review.SKIP_RECORD).unlink()
        screen, lines = self.case.screen("k")
        decision = review.review_attempt(self.root, screen=screen, talk_first=True)
        self.assertEqual("skip", decision.decision)
        self.assertEqual(["lstatus > k"], [line for line in lines
                                           if line.startswith("lstatus > ")])

    def test_26_the_failure_card_talks_first_too(self):
        review.persist_failed_attempt(self.root, stage="execution",
                                      error=RuntimeError("an invented failure"))
        screen, lines = self.case.screen("k")
        decision = review.review_failed_attempt(self.root, screen=screen,
                                                converse=self.converse(lines),
                                                talk_first=True)
        self.assertEqual("skip", decision.decision)
        self.assertLess(lines.index("TALK"), lines.index("lstatus > k"))
        self.assertEqual(1, lines.count("TALK"))
        # (C) With no talk the failure card asks first.
        (self.root / review.SKIP_RECORD).unlink()
        screen, lines = self.case.screen("k")
        decision = review.review_failed_attempt(self.root, screen=screen, talk_first=True)
        self.assertEqual("skip", decision.decision)
        self.assertNotIn("TALK", lines)


class TheReviewKeyTests(unittest.TestCase):
    """Added (2026-11-20, the review key): ``lister`` of the two card
    reviews. With it, the keys end with "[r] review the cards", and r saves
    nothing and returns the decision "list". With no ``lister``, the keys and
    the answers are those of before. Owner, 2026-11-15: "i want an option in
    each variable card to type [r] to show me to main screen where i can see
    the previous variables harmonized". Each attempt is the INVENTED lstatus
    attempt of ProposalReviewTests."""

    KEY = "[r] review the cards"

    def setUp(self):
        self.case = ProposalReviewTests(
            methodName="test_end_of_input_leaves_the_review_resumable")
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.root = self.case.root

    def files(self):
        return {path.name: path.read_bytes() for path in sorted(self.root.iterdir())}

    def prompts(self, lines):
        return [line for line in lines if line.startswith("lstatus > ")]

    def test_27_r_on_the_card_returns_list_and_saves_nothing(self):
        review.persist_checked_attempt(self.root, self.case.checked("pass"))
        before = self.files()
        screen, lines = self.case.screen("r")
        decision = review.review_attempt(self.root, screen=screen, lister=True)
        self.assertEqual((review.LIST_OUTCOME, None),
                         (decision.decision, decision.path))
        self.assertEqual(before, self.files())
        self.assertEqual(("review", None),
                         (review.inspect_attempt(self.root).next_action,
                          review.inspect_attempt(self.root).decision))
        text = "\n".join(lines)
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing\n[c] show the harmonization code   "
                      + self.KEY, text)
        self.assertEqual(["lstatus > r"], self.prompts(lines))
        # The card is still open, so the next pass decides it.
        screen, lines = self.case.screen("a")
        decision = review.review_attempt(self.root, screen=screen, lister=True)
        self.assertEqual("approve", decision.decision)

    def test_27_r_starts_no_talk_and_the_long_answer_works_too(self):
        review.persist_checked_attempt(self.root, self.case.checked("review"))

        def converse(_root):
            raise AssertionError("r must start no talk")

        for answer in ("R", " review the cards "):
            with self.subTest(answer=answer):
                screen, _lines = self.case.screen(answer)
                decision = review.review_attempt(self.root, screen=screen,
                                                 converse=converse, lister=True)
                self.assertEqual(review.LIST_OUTCOME, decision.decision)
        self.assertEqual("review", review.next_resume_action(self.root))

    def test_27_the_failure_card_returns_list_and_saves_nothing(self):
        review.persist_failed_attempt(self.root, stage="execution",
                                      error=RuntimeError("an invented failure"))
        before = self.files()
        screen, lines = self.case.screen("r")
        decision = review.review_failed_attempt(self.root, screen=screen, lister=True)
        self.assertEqual((review.LIST_OUTCOME, None, True),
                         (decision.decision, decision.path, decision.failed_attempt))
        self.assertEqual(before, self.files())
        self.assertEqual("failure_review", review.inspect_attempt(self.root).next_action)
        self.assertIn("[s] spawn agent (billable)   [k] skip   [m] set to missing\n"
                      + self.KEY, "\n".join(lines))

    def test_27_no_option_keeps_the_keys_and_r_asks_again(self):
        review.persist_checked_attempt(self.root, self.case.checked("pass"))
        screen, lines = self.case.screen("r", "k")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertEqual(["lstatus > r", "lstatus > k"], self.prompts(lines))
        text = "\n".join(lines)
        self.assertNotIn("[r]", text)
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing\n[c] show the harmonization code\n", text)
        failed = ProposalReviewTests(
            methodName="test_end_of_input_leaves_the_review_resumable")
        failed.setUp()
        self.addCleanup(failed.tearDown)
        review.persist_failed_attempt(failed.root, stage="execution",
                                      error=RuntimeError("an invented failure"))
        screen, lines = self.case.screen("r", "k")
        decision = review.review_failed_attempt(failed.root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertEqual(["lstatus > r", "lstatus > k"], self.prompts(lines))
        self.assertNotIn("[r]", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
