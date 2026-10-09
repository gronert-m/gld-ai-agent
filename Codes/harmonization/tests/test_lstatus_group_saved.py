"""Saved results of an lstatus group variable get the group rule for free.

Added (2026-10-09, the lstatus group). Owner, 2026-10-09: "It should just be
everyone in lstatus = 1", and "if there are outside lf or non employed w
values we should just show that in the numbers, not add a layer here that
would block. Just flag that". A result saved before this build has no group
record. On the next run it gets a free copy that runs with the group rule,
as the copy of the education-age rule: a result with no decision (or a
skip) always, and an approved result when its replay with the rule changes.
The copy asks for a new approval. No model call runs.

The saved fixture files come from a first run of the invented survey of the
job tests (test_approved_columns.JobRunCase) with the behavior of before:
no group rule, and (for the failed card) the employed universe check as a
fail. The second run has a scripted runner that records each session, and
the tests assert that it records none. Every column, code and value in here
is invented. No model call and no network call happen.
"""
from __future__ import annotations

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

import checker_layer  # noqa: E402
import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import specialized_checks  # noqa: E402
import template_adapter  # noqa: E402
from test_approved_columns import (  # noqa: E402
    COLUMNS, JobRunCase, run_answers, start_of)
from test_lstatus_group import industry_copy  # noqa: E402

# The fixture lstatus is [None, 3, 1, 3] (test_approved_columns.LSTATUS):
# only the third invented person is employed.
EVERYONE = ["0111", "4711", "8610", "4711"]
EMPLOYED_ONLY = ["", "", "8610", ""]
TITLE = "Labour (IND) 1/"


def old_employed(run):
    """The employed universe check of before 2026-10-09: a fail."""
    cols = run.columns("lstatus", check="employed_universe")
    if cols:
        run.count("employed_universe",
                  sum(not checker_layer.missing(value) and not checker_layer.equal(status, 1)
                      for value, status in zip(run.values, cols[0])),
                  "Job variables must be missing outside confirmed employment, "
                  "including unknown labor status.")


class SavedCase(JobRunCase):
    """The job survey with the invented text column ind."""

    IND = EVERYONE

    def setUp(self):
        self.case = rf.payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns={**COLUMNS, "ind": list(self.IND)},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement",
                          "hours": "Hours worked last week",
                          "firm_lo": "Firm size, lower bound",
                          "firm_hi": "Firm size, upper bound",
                          "ind": "Industry of the main job"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / rf.payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")

    def first_run(self, *industry, old_check=False, pause=False):
        """The run of before: no group rule. ``industry`` holds the answers
        of the industry_orig card; with ``pause`` the run stops at that
        card. It returns the saved attempt and the card."""
        script = self.script()
        script.find_columns["industry_orig"] = ["ind"]
        script.proposals["industry_orig"] = lambda _opening: industry_copy("ind")
        with mock.patch.object(template_adapter, "group_rules",
                               lambda *_args, **_kwargs: ()), \
                mock.patch.object(specialized_checks, "_employed",
                                  old_employed if old_check
                                  else specialized_checks._employed):
            answers = run_answers(industry_orig=list(industry))
            if pause:
                answers = answers[:start_of("industry_orig")]
            code, lines, _held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertIn(code, (0, 2), text)
        card = self.card_of(text)
        self.assertIn("universe       everyone", card)
        self.assertNotIn("employed (lstatus = 1)", card)
        attempt = self.attempt("industry_orig")
        result = self.record("industry_orig", proposal_review.RESULT_RECORD)
        self.assertNotIn("template_universe", result["diagnostics"])
        return attempt, card

    def again(self, *answers):
        """The next run of IND with this build, and a runner that records
        each session."""
        script = rf.RunScript()
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="IND", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertIn(code, (0, 2), text)
        self.assertEqual([], script.kinds())
        return text

    @staticmethod
    def card_of(text):
        start = text.rindex(TITLE)
        return text[start:text.index("industry_orig >", start)]

    def task(self):
        return json.loads((self.attempt("industry_orig") / "task.json").read_text())


class TheUndecidedTests(SavedCase):
    def test_a_failed_result_with_a_skip_becomes_approvable(self):
        first, card = self.first_run("k", old_check=True)
        # The card of before: the employed universe check failed, and the
        # answer was [k].
        self.assertIn("Approval is unavailable for this result", card)
        self.assertEqual("skipped", proposal_review.outcome(first))
        text = self.again("a")
        card = self.card_of(text)
        self.assertEqual((section_run.GROUP_RULE_COPY, first.name),
                         (self.task()["origin"], self.task()["copied_from"]))
        self.assertIn("universe       employed (lstatus = 1)", card)
        self.assertIn("people asked   1", card)
        self.assertRegex(card, r"not asked \(outside the universe\) +3\n")
        self.assertRegex(card, r"  of which answered anyway +3\n")
        self.assertIn("3 people outside employment answered ind (lstatus is not 1 or "
                      "is blank). The do-file sets them to blank, as for the other "
                      "job variables.", " ".join(card.split()))
        self.assertIn("Ready for your decision", card)
        self.assertIn("[a] approve", text[text.rindex(TITLE):])
        self.assertNotIn("Approval is unavailable", card)
        self.assertEqual("approved", proposal_review.outcome(self.attempt("industry_orig")))
        result = self.record("industry_orig", proposal_review.RESULT_RECORD)
        self.assertEqual({"rule": ["ne", "lstatus", 1], "rows": 3, "answered": 3},
                         result["diagnostics"]["template_universe"])
        self.assertIn('replace industry_orig = "" if lstatus != 1',
                      (self.attempt("industry_orig") / proposal_review.RENDERED_BLOCK)
                      .read_text())

    def test_a_result_with_no_decision_gets_the_copy(self):
        # The first run pauses at the industry_orig card.
        first, _card = self.first_run(pause=True)
        self.assertEqual("open", proposal_review.outcome(first))
        text = self.again("a")
        self.assertEqual(section_run.GROUP_RULE_COPY, self.task()["origin"])
        self.assertIn("universe       employed (lstatus = 1)", self.card_of(text))
        self.assertEqual("approved", proposal_review.outcome(self.attempt("industry_orig")))

    def test_a_copy_is_not_copied_again(self):
        self.first_run(pause=True)
        self.again()
        copied = self.attempt("industry_orig")
        self.again()
        self.assertEqual(copied, self.attempt("industry_orig"))


class TheApprovedTests(SavedCase):
    def test_an_approval_whose_replay_changes_gets_the_copy(self):
        # The first run approves a result of before: the values outside
        # employment stayed (the check of this build is a review).
        first, _card = self.first_run("a")
        self.assertEqual("approved", proposal_review.outcome(first))
        text = self.again("a")
        self.assertEqual((section_run.GROUP_RULE_COPY, first.name),
                         (self.task()["origin"], self.task()["copied_from"]))
        self.assertNotEqual(first, self.attempt("industry_orig"))
        card = self.card_of(text)
        self.assertIn("universe       employed (lstatus = 1)", card)
        self.assertNotIn("the approved result changed", text)
        # The copy asked for a new approval, and the answer approved it.
        self.assertEqual("approved", proposal_review.outcome(self.attempt("industry_orig")))


class TheUnchangedTests(SavedCase):
    IND = EMPLOYED_ONLY

    def test_an_approval_whose_replay_does_not_change_stays(self):
        first, _card = self.first_run("a")
        self.assertEqual("approved", proposal_review.outcome(first))
        text = self.again()
        self.assertEqual(first, self.attempt("industry_orig"))
        self.assertNotIn(TITLE + "4 - industry_orig", text)
        self.assertEqual("approved", proposal_review.outcome(first))


class TheSkippedTests(SavedCase):
    def test_a_skip_of_a_result_that_passed_stays_a_skip(self):
        # The other direction of the failed skip: a result that the check of
        # this build passes, skipped on purpose, gets no copy and no card.
        first, _card = self.first_run("k")
        self.assertEqual("skipped", proposal_review.outcome(first))
        text = self.again()
        self.assertEqual(first, self.attempt("industry_orig"))
        self.assertNotIn(TITLE + "4 - industry_orig", text)


class ThePendingTests(unittest.TestCase):
    def test_the_pending_test_reads_the_record(self):
        import tempfile  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as folder:
            attempt = Path(folder) / "variables" / "industry_orig" / "attempts" / "a-1"
            other = Path(folder) / "variables" / "age" / "attempts" / "a-1"
            for root in (attempt, other):
                root.mkdir(parents=True)

            def saved(root, diagnostics):
                (root / proposal_review.RESULT_RECORD).write_text(
                    json.dumps({"diagnostics": diagnostics}))

            reads = {}

            def read(root):
                return json.loads((root / proposal_review.RESULT_RECORD).read_text())

            with mock.patch.object(proposal_review, "_read_result", read):
                for name, diagnostics, pending in (
                        ("no record", {}, True),
                        ("a record of 2026-10-08",
                         {"template_universe": {"rule": ["ne", "lstatus", 1], "rows": 3}},
                         True),
                        ("a record of this build",
                         {"template_universe": {"rule": ["ne", "lstatus", 1], "rows": 3,
                                                "answered": 0}}, False)):
                    saved(attempt, diagnostics)
                    reads[name] = section_run._group_rule_pending(attempt)
                    self.assertEqual(pending, reads[name], name)
                # A variable with no group never has a pending rule.
                saved(other, {})
                self.assertFalse(section_run._group_rule_pending(other))

    def test_the_failed_test_reads_the_checker_report(self):
        def report(status, *findings):
            return {"status": status, "report": {"findings": [
                {"check": check, "status": state} for check, state in findings]}}

        cases = (
            ("only the employed universe failed",
             report("fail", ("employed_universe", "fail"), ("evidence", "review")), True),
            ("each of the three checks failed",
             report("fail", ("employed_universe", "fail"),
                    ("unemployment_duration_universe", "fail"),
                    ("labor_status_universe", "blocked")), True),
            ("another check failed too",
             report("fail", ("employed_universe", "fail"), ("type_domain", "fail")), False),
            ("another check failed alone", report("fail", ("type_domain", "fail")), False),
            ("the result passed", report("review", ("employed_universe", "review")), False),
            ("no checker report", None, False))
        for name, checker, expected in cases:
            with self.subTest(case=name), mock.patch.object(
                    proposal_review, "_read_checker", lambda _root, held=checker: held):
                self.assertEqual(expected, section_run._failed_on_group_checks(Path("a-1")))


if __name__ == "__main__":
    unittest.main()
