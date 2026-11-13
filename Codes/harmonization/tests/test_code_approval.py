"""The approval of reused cards by code in the whole run (2026-10-27).

Added (2026-10-27, from the comparison to the run). The owner's answer of
2026-10-26: the reused variables are "approved in the end", with "an option
to just inspect". In the card pass of the whole run, a reused card that
passes every check of reuse_cards.code_reason gets its approval from code,
and no card shows. One green count line comes at the end of the run, and
the review question opens a code-approved card with all its keys. Every
other reused card shows as a normal card.

The fixture is the invented survey of run_fixtures with an invented reuse
plan of two GEO cards (subnatid1 and urban) beside it. Every survey, name,
code, value, count, gap and gate share here is invented. One scripted
runner answers every session, so no model call and no network call happen.
Each rule is tested in both directions.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import plan_fixtures as fixtures  # noqa: E402 - the Capture stream
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import reuse_cards  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import test_reuse_assessment_flow as flow  # noqa: E402
from test_reuse_cards import (LINES, REFERENCE, REFERENCE_GLD, SUBNATID1,  # noqa: E402
                              URBAN, ReuseCase, chain_entry)

# An invented gate record that passed (compare_gate.check).
GATE = {"status": "pass", "rows": 4, "agree": 4, "share": 1.0,
        "text": "4 of 4 reference rows agree (100.0%)."}
QUESTION = section_run.REVIEW_QUESTION
CODE_TEXT = ("Code approved 2 reused variables from the reuse plan of TST 2023 "
             "V02. Type a name at the last question to open one.")
SCRATCH = os.environ.get("GLD_SAMPLE_DIR")


def gated(entry: dict) -> dict:
    """The plan entry with the record of a passed fidelity gate."""
    held = copy.deepcopy(entry)
    held["card"]["gate"] = dict(GATE)
    return held


def year_child(operator: str, value) -> dict:
    """urban with a scope that reads the survey constant year (SUR comes
    before GEO in the template order), so a change of year runs it again."""
    return chain_entry("urban", "Urban_Rural", [([1], 1), ([2], 0)],
                       dependencies=["year"],
                       scope={"input": {"gld_variable": "year"},
                              "operator": operator, "value": value})


class CodeCase(rf.RunCase):
    """The whole run of run_fixtures with a reuse plan of the GEO cards."""

    write_plan = ReuseCase.write_plan
    assessed = flow.AssessmentFlowTests.assessed
    write_assessed = flow.AssessmentFlowTests.write_assessed

    def setUp(self):
        super().setUp()
        self.root = self.survey.parent
        do_file = (self.root / REFERENCE / REFERENCE_GLD / "Programs"
                   / f"{REFERENCE_GLD}_ALL.do")
        do_file.parent.mkdir(parents=True, exist_ok=True)
        do_file.write_text("*<_urban_>\n\tgen urban = .\n*</_urban_>\n",
                           encoding="utf-8")
        self.do_file = do_file
        self.raw = (self.case.stata / "persons.dta").resolve()

    def answers_without(self, names, *extra):
        """The card answers of a first run, less the cards of ``names``,
        then ``extra``."""
        held = [answer for name, answer in zip(rf.card_names(), rf.card_answers())
                if name not in names]
        return (*held, *extra)

    def whole_run(self, *answers, screen=None):
        ask, lines, held = self.answers(*answers)
        if screen is None:
            code = survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=rf.RunScript().factory)
        else:
            code = survey_run.run(self.survey, screen=screen(ask),
                                  runner_factory=rf.RunScript().factory)
        return code, lines, held

    def attempt(self, variable: str) -> Path:
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return self.work / pointer["attempt_ref"]

    def task(self, variable: str) -> dict:
        return json.loads((self.attempt(variable) / "task.json").read_text())

    def titles(self, lines, variable) -> int:
        return lines.count(rf.plain_title([variable]))

    def code_line(self, lines) -> int:
        """The index of the first line of the count line, or -1."""
        for index, line in enumerate(lines):
            if line.startswith("ok    Code approved"):
                text = " ".join(part.strip() for part in lines[index:index + 2])
                self.assertEqual("ok " + CODE_TEXT, " ".join(text.split()))
                return index
        return -1


class TheCodeApprovalTests(CodeCase):

    def test_a_qualifying_reused_card_is_approved_by_code_with_no_card(self):
        self.write_plan(gated(URBAN), gated(SUBNATID1))
        code, lines, held = self.whole_run(*self.answers_without(("subnatid1", "urban")))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        for variable in ("subnatid1", "urban"):
            self.assertEqual(0, self.titles(lines, variable), text)
            attempt = self.attempt(variable)
            self.assertEqual("approved", review.outcome(attempt))
            self.assertTrue((attempt / review.APPROVAL_RECORD).is_file())
            record = reuse_cards.code_approval(attempt)
            self.assertIsNotNone(record)
            self.assertEqual(("code", "reuse plan", "TST 2023 V02"),
                             (record["approved_by"], record["rule"], record["reference"]))
            self.assertEqual(GATE, record["gate"])
            self.assertEqual(LINES, record["reference_lines"])
            self.assertEqual("pass", record["checker_status"])
        # The count line comes once, in green (the mark ok), before the
        # review question. It names no variable.
        at = self.code_line(lines)
        self.assertGreater(at, 0, text)
        self.assertEqual(1, text.count("Code approved"))
        self.assertEqual("", lines[at - 1])
        self.assertLess(at, next(index for index, line in enumerate(lines)
                                 if line.startswith(QUESTION)))
        self.assertNotIn("subnatid1", " ".join(lines[at:at + 2]))
        # The counts treat a code approval as an approval: the first run
        # without a plan approves 11 cards with the same two.
        summary = next(line for line in lines if line.startswith("ok    TST_2024_LFS:"))
        self.assertIn("11 approved", summary)

    def test_a_card_with_no_gate_record_shows_as_before(self):
        # The other direction: the plan entries hold no passed gate, so both
        # cards show, and [a] approves them as before.
        self.write_plan(URBAN, SUBNATID1)
        code, lines, held = self.whole_run(*rf.card_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        for variable in ("subnatid1", "urban"):
            self.assertEqual(1, self.titles(lines, variable), text)
            self.assertIsNone(reuse_cards.code_approval(self.attempt(variable)))
            self.assertEqual("approved", review.outcome(self.attempt(variable)))
        self.assertEqual(-1, self.code_line(lines))

    def test_a_section_run_shows_every_reused_card(self):
        # Code approves only in the card pass of the whole run.
        self.write_plan(gated(URBAN), gated(SUBNATID1))
        ask, lines, held = self.answers("a", "a")
        code = section_run.run(self.survey, section="GEO", say=lines.append, ask=ask,
                               runner_factory=rf.refuse)
        self.assertEqual(0, code, "\n".join(lines))
        for variable in ("subnatid1", "urban"):
            self.assertEqual(1, self.titles(lines, variable))
            self.assertIsNone(reuse_cards.code_approval(self.attempt(variable)))
        # Added (2026-10-28, the section run): with no code approval, the
        # run ends as before, with no count line and no question of a review.
        self.assertEqual(-1, self.code_line(lines))
        self.assertFalse(any(line.startswith(section_run.REVIEW_SECTION) for line in lines))

    def test_a_section_run_names_and_opens_the_code_approvals_of_before(self):
        """Added (2026-10-28, the section run). A --section run after a whole
        run that approved two reused cards by code. The run showed no count
        line and asked no review question, so the person could not see or
        open those cards."""
        self.write_plan(gated(URBAN), gated(SUBNATID1))
        code, lines, held = self.whole_run(*self.answers_without(("subnatid1", "urban")))
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertIsNotNone(reuse_cards.code_approval(self.attempt("urban")))
        ask, lines, held = self.answers("urban", "m", "")
        code = section_run.run(self.survey, section="GEO", say=lines.append, ask=ask,
                               runner_factory=rf.refuse, with_prerequisites=True)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        # (C) The count line names the code approvals once, before the
        # question of a review.
        at = self.code_line(lines)
        self.assertGreater(at, 0, text)
        self.assertEqual(1, text.count("Code approved"))
        self.assertLess(at, next(index for index, line in enumerate(lines)
                                 if line.startswith(section_run.REVIEW_SECTION)))
        # (W) No do-file step follows a --section run, so its prompt does
        # not name one.
        self.assertFalse(any(line.startswith(QUESTION) for line in lines))
        # (C) The question opens the code-approved urban card with its keys,
        # and [m] replaces the code approval in a copy of the attempt.
        self.assertEqual(1, self.titles(lines, "urban"), text)
        self.assertEqual("missing", review.outcome(self.attempt("urban")))
        self.assertIsNone(reuse_cards.code_approval(self.attempt("urban")))
        self.assertIn(section_run.REOPENED_FROM, self.task("urban"))
        # (W) subnatid1 keeps its code approval and shows no card.
        self.assertEqual(0, self.titles(lines, "subnatid1"), text)
        self.assertIsNotNone(reuse_cards.code_approval(self.attempt("subnatid1")))


class TheRecordsTests(CodeCase):
    """The do-file, the resume and the counts treat a code approval as an
    approval."""

    def plain_plan(self):
        import assembly  # noqa: PLC0415 - export_do puts Codes/assembly on the path

        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")

    def test_the_do_file_and_the_resume(self):
        import export_do  # noqa: PLC0415
        import resume_scan  # noqa: PLC0415

        self.plain_plan()
        self.write_plan(gated(URBAN), gated(SUBNATID1))
        code, lines, held = self.whole_run(*self.answers_without(("subnatid1", "urban")))
        self.assertEqual(0, code, "\n".join(lines))
        result = export_do.export_survey(self.survey)
        for variable in ("subnatid1", "urban"):
            self.assertIn(variable, result.included)
            pointer = json.loads((self.work / "variables" / variable / "current.json")
                                 .read_text())
            self.assertEqual("approve", resume_scan.decided(self.survey, variable,
                                                            pointer["payload_revision"]))
        # A rerun shows no card for them and puts them on no list of the
        # cards of an earlier run. The count line shows again.
        code, again, held = self.whole_run()
        text = "\n".join(again)
        self.assertEqual(0, code, text)
        self.assertEqual(0, self.titles(again, "urban"), text)
        # CHANGED (2026-11-12, the list of all cards): the end of the run now
        # lists every card above the question of a review, so subnatid1 and
        # urban are on that list. The rule of this test is about the list of
        # the cards of an earlier run, which comes before it. So the test
        # looks at the lines before the list of all cards, and it also checks
        # that the new list holds the two variables.
        head = section_run.REVIEW_LIST.split("(")[0]
        first = next(index for index, line in enumerate(again) if line.startswith(head))
        listed = [line for line in again[:first]
                  if re.match(r"\s+\d+ (subnatid1|urban)\s", line)]
        self.assertEqual([], listed, text)
        shown = [line.split()[1] for line in again[first:]
                 if re.match(r"\s+\d+ (subnatid1|urban)\s", line)]
        self.assertEqual({"subnatid1", "urban"}, set(shown), text)
        # The other direction: the card of age, which the person approved,
        # is on that list.
        self.assertTrue(any(re.match(r"\s+\d+ age\s", line) for line in again), text)
        self.assertGreater(self.code_line(again), 0, text)


class TheCardsThatShowTests(CodeCase):
    """A reused card with a flag, a new source, a checker status other than
    pass or a benchmark gap shows its card."""

    def run_one_shown(self, *entries, shown="urban"):
        code, lines, held = self.whole_run(*self.answers_without(
            tuple(name for name in ("subnatid1", "urban") if name != shown)))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(1, self.titles(lines, shown), text)
        self.assertIsNone(reuse_cards.code_approval(self.attempt(shown)))
        self.assertEqual("approved", review.outcome(self.attempt(shown)))
        other = "subnatid1" if shown == "urban" else "urban"
        self.assertEqual(0, self.titles(lines, other), text)
        self.assertIsNotNone(reuse_cards.code_approval(self.attempt(other)))
        return lines

    def code_entry(self, entry):
        return gated(self.assessed(entry, "reuse", execution="code"))

    def test_a_flag_in_reuse_shows_the_card(self):
        flagged = self.code_entry(URBAN)
        flagged["assessment"]["flags"] = ["An invented flag of the decision."]
        self.write_assessed(self.code_entry(SUBNATID1), flagged)
        lines = self.run_one_shown()
        self.assertIn("An invented flag of the decision.", "\n".join(lines))
        self.assertIn("ok    Code approved 1 reused variable from the reuse plan of "
                      "TST 2023 V02.", "\n".join(lines))

    def test_a_new_source_finding_shows_the_card(self):
        found = self.code_entry(URBAN)
        found["assessment"]["new_sources"] = [{
            "source": {"dataset": "persons.dta", "variable": "Area_type"},
            "disposition": "affects_existing", "reason": "An invented reason."}]
        self.write_assessed(self.code_entry(SUBNATID1), found)
        self.run_one_shown()

    def test_an_entry_with_a_new_source_shows_the_card(self):
        marked = gated(URBAN)
        marked["new_source"] = True
        self.write_plan(marked, gated(SUBNATID1))
        self.run_one_shown()

    def test_a_benchmark_gap_shows_the_card(self):
        # The wiring: a reason of the result checks shows the card. The rule
        # of the stored rows has its own tests below.
        def gap(_attempt, variable):
            return "a benchmark gap over the flag" if variable == "urban" else None

        self.write_plan(gated(URBAN), gated(SUBNATID1))
        with mock.patch.object(reuse_cards, "_benchmark_reason", side_effect=gap):
            self.run_one_shown()


class TheReviewTests(CodeCase):
    """The review question and a parent change after a code approval."""

    def test_the_review_question_opens_a_code_approved_card_and_replaces_it(self):
        self.write_plan(gated(URBAN), gated(SUBNATID1))
        code, lines, held = self.whole_run(
            *self.answers_without(("subnatid1", "urban")), "urban", "m", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # The card shows once, at the review question, with all its keys.
        self.assertEqual(1, self.titles(lines, "urban"), text)
        start = lines.index(rf.plain_title(["urban"]))
        keys = next(line for line in lines[start:] if line.startswith("[a] approve"))
        for key in ("[a]", "[s]", "[k]", "[m]"):
            self.assertIn(key, keys)
        attempt = self.attempt("urban")
        self.assertEqual("missing", review.outcome(attempt))
        self.assertIn(section_run.REOPENED_FROM, self.task("urban"))
        self.assertIsNone(reuse_cards.code_approval(attempt))
        old = attempt.parent / self.task("urban")[section_run.REOPENED_FROM]
        self.assertIsNotNone(reuse_cards.code_approval(old))
        self.assertIn("1 set to missing", lines[-2])

    def test_the_end_of_input_at_the_reopened_card_keeps_the_code_approval(self):
        self.write_plan(gated(URBAN), gated(SUBNATID1))
        code, lines, held = self.whole_run(
            *self.answers_without(("subnatid1", "urban")), "urban")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn(section_run.REOPENED_FROM, self.task("urban"))
        self.assertIsNotNone(reuse_cards.code_approval(self.attempt("urban")))

    def test_a_parent_change_with_the_same_numbers_keeps_the_code_approval(self):
        # year set to missing: "year != -1" holds for every row either way,
        # so the numbers of urban do not change.
        self.write_plan(gated(year_child("ne", -1)), gated(SUBNATID1))
        code, lines, held = self.whole_run(
            *self.answers_without(("subnatid1", "urban")), "year", "m", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(0, self.titles(lines, "urban"), text)
        self.assertIn(section_run.KEPT_SAME.format(variable="urban"), lines)
        record = reuse_cards.code_approval(self.attempt("urban"))
        self.assertIsNotNone(record)
        self.assertIn("kept_from", record)
        self.assertIn(section_run.REOPENED_FROM, self.task("urban"))

    def test_a_parent_change_with_other_numbers_shows_the_card(self):
        # year set to missing: "year == 2024" holds for no row now, so urban
        # gets other numbers, and its card shows for the person.
        self.write_plan(gated(year_child("eq", 2024)), gated(SUBNATID1))
        code, lines, held = self.whole_run(
            *self.answers_without(("subnatid1", "urban")), "year", "m", "a", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(1, self.titles(lines, "urban"), text)
        self.assertNotIn(section_run.KEPT_SAME.format(variable="urban"), lines)
        self.assertIsNone(reuse_cards.code_approval(self.attempt("urban")))
        self.assertEqual("approved", review.outcome(self.attempt("urban")))

    def test_the_count_line_on_the_styled_screen(self):
        """The count line is green on a styled screen, and the plain form
        has no escape code. The two forms go to GLD_SAMPLE_DIR when it is
        set (the screen samples of the build)."""
        self.write_plan(gated(URBAN), gated(SUBNATID1))
        env = {key: value for key, value in os.environ.items()
               if key not in ("GLD_PLAIN", "GLD_THEME")}
        env["GLD_GLYPHS"] = "unicode"
        with mock.patch.dict(os.environ, env, clear=True):
            stream = fixtures.Capture(tty=True)
            code, _lines, _held = self.whole_run(
                *self.answers_without(("subnatid1", "urban")),
                screen=lambda ask: plan_page.Screen(stream=stream, ask=ask))
        self.assertEqual(0, code)
        styled = stream.getvalue()
        self.assertIn("\x1b[32m✓ Code approved 2 reused variables", styled)
        if SCRATCH:
            Path(SCRATCH, "count-line-styled.txt").write_text(styled, encoding="utf-8")


class TheRuleTests(unittest.TestCase):
    """reuse_cards.code_reason on invented attempt folders."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.attempt = Path(self._tmp.name) / "variables" / "urban" / "attempts" / "a1"
        self.attempt.mkdir(parents=True)
        self.write("task.json", {"origin": "reused", "plan_entry_sha256": "c" * 64,
                                 "variable": "urban"})
        self.write("checker.json", {"schema_version": "1.0", "variable": "urban",
                                    "status": "pass"})
        self.plan = reuse_cards.Plan(path=Path(self._tmp.name) / "plan.json",
                                     reference="TST 2023 V02",
                                     cards={"urban": gated(URBAN)})
        # The checker record of a real attempt points to its result with
        # hashes. These folders hold no result, so the read of the checker
        # gives the invented status of checker.json.
        patcher = mock.patch.object(
            review, "_read_checker",
            side_effect=lambda root: json.loads((root / "checker.json").read_text()))
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name, value):
        (self.attempt / name).write_text(json.dumps(value), encoding="utf-8")

    def reason(self, **options):
        return reuse_cards.code_reason(self.attempt, self.plan, "urban", **options)

    def stored(self, *, gap=1.5, year_flag=None):
        self.write(benchmark_tools.COMPARISON_FILE, {"stored": {
            "variable": "urban", "groups": [{
                "source": "WDI", "year": 2024, "year_flag": year_flag,
                "rows": [{"label": "1 Urban", "ours": 51.5, "published": 50.0,
                          "gap": gap}]}]}})

    def test_a_card_that_passes_every_check_qualifies(self):
        self.assertIsNone(self.reason())
        self.stored(gap=9.9)
        self.assertIsNone(self.reason())

    def test_a_checker_status_other_than_pass(self):
        for status in ("review", "fail", "blocked"):
            with self.subTest(status=status):
                self.write("checker.json", {"schema_version": "1.0", "variable": "urban",
                                            "status": status})
                self.assertEqual("a checker status other than pass", self.reason())
                # The checks of the plan come before the result is checked.
                self.assertIsNone(self.reason(checked=False))

    def test_a_benchmark_gap_over_the_flag_and_a_year_flag(self):
        self.stored(gap=-10.5)
        self.assertEqual("a benchmark gap over the flag", self.reason())
        self.stored(gap=10.0)
        self.assertIsNone(self.reason())
        self.stored(gap=0.5, year_flag="The figure is of 2021, not the survey year.")
        self.assertEqual("a benchmark year flag", self.reason())

    def test_a_copy_another_origin_and_another_plan_entry(self):
        self.write("task.json", {"origin": "reused", "plan_entry_sha256": "c" * 64,
                                 "reopened_from": "a0"})
        self.assertEqual("a copy of another card",
                         self.reason(copies=(section_run.REOPENED_FROM,)))
        self.write("task.json", {"origin": None, "plan_entry_sha256": "c" * 64})
        self.assertEqual("not a reused card", self.reason())
        self.write("task.json", {"origin": "reused", "plan_entry_sha256": "d" * 64})
        self.assertEqual("no current plan entry", self.reason())

    def test_a_gate_that_did_not_pass(self):
        self.plan.cards["urban"]["card"]["gate"]["status"] = "fail"
        self.assertEqual("no passed fidelity gate", self.reason())
        del self.plan.cards["urban"]["card"]["gate"]
        self.assertEqual("no passed fidelity gate", self.reason())

    def test_the_flags_of_the_reuse_record(self):
        self.write(reuse_cards.ASSESSMENT_NAME, {"assessment": {"flags": ["An invented flag."]}})
        self.assertEqual("a flag in REUSE", self.reason())
        self.write(reuse_cards.ASSESSMENT_NAME, {"assessment": {"new_sources": [{}]}})
        self.assertEqual("a new-source finding", self.reason())
        self.write(reuse_cards.ASSESSMENT_NAME, {"assessment": {"flags": []}})
        self.assertIsNone(self.reason())

    def test_the_record_follows_a_kept_approval_only(self):
        target = self.attempt.parent / "a2"
        target.mkdir()
        # No approval.json: the record is no code approval, and nothing is
        # copied.
        self.write(reuse_cards.CODE_APPROVAL_NAME, {"approved_by": "code"})
        self.assertIsNone(reuse_cards.code_approval(self.attempt))
        self.assertTrue(reuse_cards.keep_code_approval(self.attempt, target))
        self.assertFalse((target / reuse_cards.CODE_APPROVAL_NAME).exists())
        self.write(review.APPROVAL_RECORD, {"decision": "approve"})
        self.assertIsNotNone(reuse_cards.code_approval(self.attempt))
        self.assertTrue(reuse_cards.keep_code_approval(self.attempt, target))
        copied = json.loads((target / reuse_cards.CODE_APPROVAL_NAME).read_text())
        self.assertEqual("a1", copied["kept_from"])


if __name__ == "__main__":
    unittest.main()
