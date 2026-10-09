"""The checks and the display of a card (build B4b, item 15).

Added (2026-10-01, B4b item 15). Owner, 2026-10-01: "Can we also remove the
checker in the output? we dont need that". The spec: "The CHECKER block
leaves the card. The checks still run and still decide [a]. A failed or
blocked check shows one line with the reason. The "Type reviewed" prompt
goes away." The approved default: the review lines do not move to NOTES.

The attempts are the invented attempts of test_proposal_review.py and
test_variable_card.py, and the code cards use the helpers of
test_automatic_variables.py, by module import. Every value is invented. No
model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_cards  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import test_automatic_variables as auto  # noqa: E402
import test_proposal_review as lstatus_cards  # noqa: E402
import test_variable_card as variable_cards  # noqa: E402

READY = "Ready for your decision"
UNAVAILABLE = "Approval is unavailable for this result"
REVIEW_MESSAGE = "An invented review finding that the card does not show."


def fixture(module_class, method):
    """One fixture case of another test module, set up for this test."""
    case = module_class(methodName=method)
    case.setUp()
    return case


def screen(*answers):
    lines: list[str] = []
    held = list(answers)

    def ask(prompt):
        answer = held.pop(0) if held else None
        lines.append(prompt + ("" if answer is None else answer))
        return answer

    return plan_page.Screen(say=lines.append, ask=ask), lines


def with_findings(checked, status, findings):
    """The invented checked result with these findings after the mapping
    pass, and the worst status ``status``."""
    kept = [checked.report["findings"][0], *findings]
    summary: dict[str, int] = {}
    for item in kept:
        summary[item["status"]] = summary.get(item["status"], 0) + 1
    report = {**checked.report, "status": status, "findings": kept,
              "summary": summary}
    return replace(checked, report=report, checker_status=status,
                   checker_report_revision=lstatus_cards.canonical_revision(report))


def finding(check, status, message):
    return {"check": check, "status": status, "message": message,
            "metrics": {"affected_rows": 1}}


class TheLstatusCardTests(unittest.TestCase):
    """Tests 3, 4, 5, 6 and 9 on the invented lstatus attempt."""

    def setUp(self):
        self.case = fixture(lstatus_cards.ProposalReviewTests,
                            "test_pass_screen_prints_result_and_saves_approval")
        self.addCleanup(self.case.tearDown)
        self.root = self.case.root

    def persist(self, status, findings):
        checked = with_findings(self.case.checked(status), status, findings)
        review.persist_checked_attempt(self.root, checked)

    def test_a_review_card_shows_no_checker_block_and_reads_ready(self):
        # Test 9.
        self.persist("review", [finding("eligible_coverage", "review",
                                        REVIEW_MESSAGE)])
        shown, lines = screen()
        review.render_review(shown, self.root)
        text = "\n".join(lines)
        self.assertNotIn("CHECKER", text)
        self.assertNotIn(REVIEW_MESSAGE, text)
        self.assertNotIn("Review the findings before approving", text)
        self.assertEqual("ok    " + READY, lines[-1])

    def test_a_fail_card_gives_one_check_line_and_no_approval(self):
        # Test 3: the failed check gives one line; the review finding gives
        # none (the other direction).
        self.persist("fail", [
            finding("eligible_coverage", "fail", "One invented route fails."),
            finding("evidence", "review", REVIEW_MESSAGE)])
        shown, lines = screen("a", "k")
        decision = review.review_attempt(self.root, screen=shown)
        verdict = lines.index("FAIL  " + UNAVAILABLE)
        self.assertEqual("FAIL eligible coverage: One invented route fails.",
                         lines[verdict + 1])
        self.assertEqual("", lines[verdict + 2])
        text = "\n".join(lines)
        self.assertNotIn(REVIEW_MESSAGE, text)
        self.assertNotIn("CHECKER", text)
        self.assertIn("A fail result cannot be approved.", text)
        self.assertNotIn("[a] approve", text)
        self.assertEqual("skip", decision.decision)
        self.assertFalse((self.root / review.APPROVAL_RECORD).exists())

    def test_a_blocked_card_gives_its_check_line(self):
        # Test 4.
        self.persist("blocked", [
            finding("evidence", "blocked", "The invented evidence is blocked.")])
        shown, lines = screen("a", "k")
        review.review_attempt(self.root, screen=shown)
        verdict = lines.index("FAIL  " + UNAVAILABLE)
        self.assertEqual("FAIL evidence: The invented evidence is blocked.",
                         lines[verdict + 1])
        self.assertIn("A blocked result cannot be approved.", "\n".join(lines))

    def test_two_findings_of_one_check_give_one_line_and_a_long_line_wraps(self):
        # Test 5, and a long line.
        # CHANGED (2026-10-09, the lstatus group): a long check line wraps at
        # words under its text, in place of a cut with "..." at the end.
        # Owner rule since 2026-10-08: "we don't like trunctation.... dont
        # put ..."; the owner's photo of 2026-10-09 showed "including
        # unk...". The test asserted one line that ended with "..." and
        # had the length len("FAIL ") + LINE_LIMIT - 4. It was
        # test_two_findings_of_one_check_give_one_line_and_a_long_line_is_cut.
        long_message = "An invented long reason " + "word " * 40
        self.persist("fail", [
            finding("eligible_coverage", "fail", "The same invented reason."),
            finding("eligible_coverage", "fail", "The same invented reason."),
            finding("mapping", "fail", long_message)])
        shown, lines = screen()
        review.render_review(shown, self.root)
        verdict = lines.index("FAIL  " + UNAVAILABLE)
        self.assertEqual("FAIL eligible coverage (2 findings): The same "
                         "invented reason.", lines[verdict + 1])
        end = verdict + 3
        while end < len(lines) and lines[end].startswith("     "):
            end += 1
        wrapped = lines[verdict + 2:end]
        self.assertGreater(len(wrapped), 1)
        self.assertTrue(wrapped[0].startswith("FAIL mapping: An invented long reason"))
        self.assertTrue(wrapped[1].startswith("     word"), wrapped)
        self.assertEqual("FAIL mapping: " + " ".join(long_message.split()),
                         " ".join(" ".join(wrapped).split()))
        for line in wrapped:
            self.assertLessEqual(len(line), len("FAIL ") + review.LINE_LIMIT - 4)
            self.assertNotIn("...", line)
        # The other direction: a short line stays one line.
        self.assertTrue(lines[verdict + 2].startswith("FAIL mapping"))
        self.assertFalse(lines[verdict + 1].endswith("..."))

    def test_a_review_result_approves_on_a_and_checker_json_keeps_the_finding(self):
        # Tests 1 and 6 on the lstatus card.
        self.persist("review", [finding("eligible_coverage", "review",
                                        REVIEW_MESSAGE)])
        shown, lines = screen("a")
        decision = review.review_attempt(self.root, screen=shown)
        self.assertEqual("approve", decision.decision)
        self.assertFalse(any(line.startswith("Type reviewed") for line in lines))
        approval = json.loads((self.root / review.APPROVAL_RECORD).read_text())
        self.assertTrue(approval["review_acknowledged"])
        checker = json.loads((self.root / review.CHECKER_RECORD).read_text())
        self.assertEqual("review", checker["status"])
        self.assertIn(("eligible_coverage", "review", REVIEW_MESSAGE),
                      [(item["check"], item["status"], item["message"])
                       for item in checker["report"]["findings"]])


class TheVariableCardTests(unittest.TestCase):
    """Tests 1 and 2 on the invented variable cards."""

    def setUp(self):
        self.case = fixture(variable_cards.VariableCardTests,
                            "test_approve_saves_the_complete_result_scope")
        self.addCleanup(self.case.doCleanups)

    def test_a_review_result_shows_no_finding_and_a_approves_at_once(self):
        # CHANGED (2026-10-02, build D head rule): the test used the
        # relationharm recode, whose result was a review only because its
        # household checks waited for build D. Owner, 2026-10-02: "So there
        # should be one household head." relationharm now has the head check
        # and can pass, so the test uses the relationcs copy, which keeps the
        # review line. Every assertion stays.
        root = self.case.attempt(
            variable_cards.copy_proposal("relationcs", "Region", "identity"),
            name="r-1")
        self.assertEqual("review", json.loads(
            (root / review.CHECKER_RECORD).read_text())["status"])
        shown, lines = screen("a")
        decision = review.review_attempt(root, screen=shown)
        text = "\n".join(lines)
        self.assertNotIn("CHECKER", text)
        self.assertNotIn("household groups", text)
        self.assertIn("ok    " + READY, lines)
        self.assertIn("[a] approve", text)
        self.assertEqual("approve", decision.decision)
        self.assertFalse(any(line.startswith("Type reviewed") for line in lines))
        self.assertTrue(json.loads((root / review.APPROVAL_RECORD).read_text())
                        ["review_acknowledged"])

    def test_a_pass_result_reads_ready_and_is_not_acknowledged(self):
        root = self.case.attempt(geo.urban_recode(), name="u-1")
        shown, lines = screen("a")
        review.review_attempt(root, screen=shown)
        self.assertIn("ok    " + READY, lines)
        self.assertFalse(json.loads((root / review.APPROVAL_RECORD).read_text())
                         ["review_acknowledged"])


class TheCodeCardTests(unittest.TestCase):
    """Tests 7 and 8: the automatic card and the constants card."""

    def test_an_automatic_card_with_a_review_finding_approves_at_once(self):
        case = fixture(auto.AutomaticCardTests,
                       "test_the_card_is_computed_by_code_and_has_no_spawn_key")
        self.addCleanup(case.doCleanups)
        real = code_cards.compute

        def with_review(*args, **kwargs):
            computed = real(*args, **kwargs)
            report = dict(computed["report"])
            report["findings"] = [*report["findings"],
                                  finding("type_domain", "review", REVIEW_MESSAGE)]
            report["status"] = "review"
            return {**computed, "report": report}

        parent = auto.approved()
        with mock.patch.object(code_cards, "compute", side_effect=with_review):
            result, lines = case.step(parent, "a")
        text = "\n".join(lines)
        self.assertEqual("done", result, text)
        self.assertNotIn("CHECKER", text)
        self.assertNotIn(REVIEW_MESSAGE, text)
        self.assertFalse(any(line.startswith("Type reviewed") for line in lines))
        folder = code_cards.record_folder(case.survey, "educat5", parent)
        approval = json.loads((folder / code_cards.APPROVAL).read_text())
        self.assertEqual(("review", True), (approval["checker_status"],
                                            approval["review_acknowledged"]))

    def records(self, year_checker):
        """Invented member records of the constants card."""
        def checker(status, findings=()):
            return {"status": status, "report": {"findings": list(findings)}}

        def member(name, value, check):
            proposal = {"survey_id": "TST_2024_LFS",
                        "construction": {"value": value,
                                         "context_basis": "an invented basis"}}
            result = {"summary": {"form": "numbers", "total_rows": 4,
                                  "missing_rows": 0, "distinct_values": 1}}
            return (name, Path("unused"), proposal, result, check)

        return [member("harmonization", "GLD", checker("pass")),
                member("year", 2023, year_checker)]

    def test_a_failed_member_gives_its_check_line_with_the_member_first(self):
        records = self.records({"status": "fail", "report": {"findings": [
            finding("metadata_value", "fail", "The invented year differs."),
            finding("evidence", "review", REVIEW_MESSAGE)]}})
        shown, lines = screen()
        code_cards.render_constants_card(shown, records)
        verdict = lines.index("FAIL  " + UNAVAILABLE)
        self.assertEqual(["FAIL year: metadata value: The invented year differs."],
                         lines[verdict + 1:])
        text = "\n".join(lines)
        self.assertNotIn("CHECKER", text)
        self.assertNotIn("year fail", text)
        self.assertNotIn("harmonization pass", text)
        self.assertNotIn(REVIEW_MESSAGE, text)
        row = code_cards._group_key_row(shown, approvable=False)
        self.assertNotIn("[a]", row)

    def test_a_review_member_reads_ready_with_no_line(self):
        # The other direction: a review member gives no check line.
        records = self.records({"status": "review", "report": {"findings": [
            finding("evidence", "review", REVIEW_MESSAGE)]}})
        shown, lines = screen()
        code_cards.render_constants_card(shown, records)
        self.assertEqual("ok    " + READY, lines[-1])
        self.assertNotIn(REVIEW_MESSAGE, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
