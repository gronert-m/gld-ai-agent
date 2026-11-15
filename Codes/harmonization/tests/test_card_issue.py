"""The card stays when one variable has an issue (2026-10-30, card issue).

Added (2026-10-30, card issue). The owner approved the build on 2026-10-30:
"The thing is i want the prep agent to be able to fix this rather than have
a specific fix.... also, it should not move to the next or skip the variable
card. it should just say there is an issue..." He chose the card agent [s]
as the fixer, and "Yes, general fix" for the check code.

The fault of the owner's laptop (GLD 0.1.0-rc19, a whole run): an integer
weight column gave the check weight_summary a numpy int64 sum. The
fingerprint of the checker report refused it ("Validated proposal cannot be
fingerprinted as JSON"), the SUR agent stopped, and the weight card never
showed. The tests make that fault on the invented survey of the whole run
(run_fixtures.py): the column loader gives the invented weights as int64.
The tests of the issue card also turn the number fix off
(checker_layer._plain keeps each value as it is, as Run.add did before), or
they raise an invented error at the fingerprint of the weight result.

Every weight, value and error message in here is invented. One scripted
runner answers every session, so no model call and no network call happen.
Each rule is tested in both directions.
"""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import escape_keys  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import questionnaire_extract  # noqa: E402
import run_common  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import specialized_checks  # noqa: E402
import survey_run  # noqa: E402
from test_weight_card import WeightRunCase, weight_retained  # noqa: E402

FINGERPRINT = "Validated proposal cannot be fingerprinted as JSON"
ISSUE = section_run.ISSUE_REASON.format(message=FINGERPRINT)
# An invented row value that an error message holds. No line may show it.
VALUE = "7.25"
NOTE = "Read the weight documentation again and revise the proposal."
# The answers of a SUR run of WeightRunCase: the constants card,
# countrycode, the keys card, wave, int_year, int_month, then weight,
# weight_q and survey (test_weight_card.WeightRunCase.run_card).
BEFORE_WEIGHT = ("k", "k", "k", "k", "k", "k")

_REAL_LOAD = run_common._load_columns
_REAL_FINGERPRINT = proposal_runtime._canonical_revision


def legacy_add(self, check, status, message, **metrics):
    """Run.add of rc19: it kept every value as it came."""
    self.findings.append({"check": check, "status": status, "message": message,
                          "metrics": metrics})


def int_weights(payload):
    """The columns of the payload with the invented weights as int64, as
    the owner's dataset gave them."""
    columns = dict(_REAL_LOAD(payload))
    if "weight" in columns:
        columns["weight"] = np.asarray(columns["weight"]).astype(np.int64)
    return columns


@contextlib.contextmanager
def laptop_fault(*, fixed: bool):
    """The integer weights of the laptop. With ``fixed`` False, Run.add keeps
    the numpy values, so the fault of rc19 happens."""
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(run_common, "_load_columns", int_weights))
        if not fixed:
            stack.enter_context(mock.patch.object(checker_layer, "_plain",
                                                  lambda value: value))
        yield


def weight_result_report(value) -> bool:
    """True for the checker report of a weight result with numbers. The
    issue card has no number, so its report is never one."""
    if not isinstance(value, dict) or value.get("checker_version") != 1 \
            or value.get("variable") != "weight":
        return False
    return any(item.get("check") == "weight_summary"
               and (item.get("metrics") or {}).get("nonmissing")
               for item in value.get("findings") or [])


def fault_at_fingerprint(error, when=weight_result_report):
    """A patch that raises ``error`` at the fingerprint of each report that
    ``when`` accepts. Every other report gets its fingerprint."""
    def fingerprint(value):
        if when(value):
            raise error() if callable(error) else error
        return _REAL_FINGERPRINT(value)
    return mock.patch.object(proposal_runtime, "_canonical_revision", fingerprint)


def once(when=weight_result_report):
    """A test for fault_at_fingerprint that accepts only the first report
    that ``when`` accepts: a short error, for example a held file."""
    seen = []

    def first(value):
        if seen or not when(value):
            return False
        seen.append(value)
        return True
    return first


def current(work: Path, variable: str) -> Path:
    pointer = json.loads((work / "variables" / variable / "current.json").read_text())
    return work / pointer["attempt_ref"]


def task_of(attempt: Path) -> dict:
    return json.loads((attempt / "task.json").read_text())


def issue_lines(lines, variable="weight"):
    """The index of the flag line of the issue of ``variable``."""
    head = f"flag  There is an issue with {variable}: "
    return [index for index, line in enumerate(lines) if line.startswith(head)]


# ---------------------------------------------------------------------------
# Every check result keeps plain Python numbers.
# ---------------------------------------------------------------------------


class PlainNumbersTests(unittest.TestCase):
    def test_run_add_keeps_plain_python_values_at_every_depth(self):
        run = checker_layer.Run("weight", {}, {"weight": [1.0]}, {}, {})
        run.add("invented", np.str_("pass"), np.str_("An invented line."),
                total=np.int64(6), share=np.float64(0.5), small=np.float32(2.5),
                flag=np.bool_(True), codes=np.array([1, 2]),
                sums=[{"code": np.int64(1), "sum": np.int64(3)}],
                pair=(np.int64(4), 5), by_code={np.int64(3): np.int8(2)})
        finding = run.findings[0]
        metrics = finding["metrics"]
        self.assertIs(int, type(metrics["total"]))
        self.assertIs(float, type(metrics["share"]))
        self.assertIs(float, type(metrics["small"]))
        self.assertIs(bool, type(metrics["flag"]))
        self.assertEqual([1, 2], metrics["codes"])
        self.assertIs(list, type(metrics["codes"]))
        self.assertIs(int, type(metrics["codes"][0]))
        self.assertIs(list, type(metrics["sums"]))
        self.assertIs(int, type(metrics["sums"][0]["code"]))
        self.assertIs(tuple, type(metrics["pair"]))
        self.assertIs(int, type(metrics["pair"][0]))
        self.assertEqual({3: 2}, metrics["by_code"])
        self.assertIs(int, type(next(iter(metrics["by_code"]))))
        self.assertIs(str, type(finding["status"]))
        self.assertIs(str, type(finding["message"]))
        # The other direction: a value with no numpy part keeps its value.
        run.add("plain", "pass", "A plain line.", count=2, rate=0.25, names=["a"])
        self.assertEqual({"count": 2, "rate": 0.25, "names": ["a"]},
                         run.findings[1]["metrics"])

    def test_an_integer_weight_column_gives_a_report_with_a_fingerprint(self):
        after = {"weight": list(np.array([1, 2, 0, 2], dtype=np.int64))}

        def report():
            run = checker_layer.Run("weight", {}, after, {}, {})
            specialized_checks.HANDLERS["weight"](run)
            return checker_layer._report(run)

        fixed = report()
        summary = next(item for item in fixed["findings"]
                       if item["check"] == "weight_summary")
        self.assertEqual(5, summary["metrics"]["sum"])
        self.assertIs(int, type(summary["metrics"]["sum"]))
        self.assertIs(str, type(fixed["variable"]))
        self.assertRegex(proposal_runtime._canonical_revision(fixed), r"\A[0-9a-f]{64}\Z")
        # The other direction: the Run.add of rc19 gives the fault of the
        # laptop, so this test sees the fault when the fix is gone.
        with mock.patch.object(checker_layer.Run, "add", legacy_add):
            old = report()
        with self.assertRaisesRegex(proposal_runtime.ProposalRuntimeError, FINGERPRINT):
            proposal_runtime._canonical_revision(old)


class SameFingerprintTests(rf.RunCase):
    """A clean whole run gives the same cards and the same report
    fingerprints as before the number fix."""

    def test_a_clean_run_keeps_its_cards_and_its_report_fingerprints(self):
        real_check = checker_layer.check_result
        pairs = []

        def both(*args, **kwargs):
            with mock.patch.object(checker_layer.Run, "add", legacy_add):
                old = real_check(*args, **kwargs)
            new = real_check(*args, **kwargs)
            pairs.append((old, new))
            return new

        script = rf.RunScript()
        script.find_columns["weight"] = ["weight"]
        script.proposals["weight"] = lambda opening: weight_retained()
        # [a] on the weight card, so the end review shows no skipped card
        # with a result again.
        answers = rf.card_answers()
        answers[rf.card_names().index("weight")] = "a"
        ask, lines, held = self.answers(*answers)
        with mock.patch.object(checker_layer, "check_result", both):
            code = survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(rf.card_names(), rf.shown_cards(lines))
        self.assertEqual([], issue_lines(lines))
        self.assertIn("weight approved", text)
        self.assertGreater(len(pairs), 20)
        self.assertIn("weight", {new["variable"] for _old, new in pairs})
        for old, new in pairs:
            self.assertEqual(json.dumps(old, sort_keys=True), json.dumps(new, sort_keys=True))
            self.assertEqual(proposal_runtime._canonical_revision(old),
                             proposal_runtime._canonical_revision(new))


# ---------------------------------------------------------------------------
# The issue card and [s] in a --section run (live cards).
# ---------------------------------------------------------------------------


class IssueCardTests(WeightRunCase):
    """The SUR agent of the invented survey with an invented weight column
    of whole numbers that the proposal keeps as the GLD weight."""

    extra = {"weight": [1, 2, 1, 2]}

    def script(self):
        script = rf.RunScript()
        script.find_columns["weight"] = ["weight"]
        script.proposals["weight"] = lambda opening: weight_retained()
        return script

    def sur(self, script, *answers, **options):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory, **options)
        return code, lines, held

    def assert_issue_card(self, lines, issue=ISSUE, *, model=True):
        """The flag line, the Saved work line and the issue card at the place
        of the weight card, then the next cards. With ``model``, the saved
        attempt is the model attempt with its proposal."""
        flags = issue_lines(lines)
        self.assertEqual(1, len(flags), "\n".join(lines))
        flag = flags[0]
        self.assertTrue(lines[flag + 1].startswith("Saved work: "), lines[flag + 1])
        saved = Path(lines[flag + 1].removeprefix("Saved work: "))
        self.assertTrue((saved / "task.json").is_file())
        self.assertIsNone(task_of(saved).get("origin"))
        if model:
            self.assertTrue((saved / "proposal.json").is_file())
        shown = rf.shown_cards(lines)
        self.assertEqual(["weight", "weight_q", "survey"], shown[-3:])
        title = next(index for index, line in enumerate(lines)
                     if line.endswith(" - weight"))
        self.assertGreater(title, flag)
        card = " ".join(" ".join(lines[title:]).split())
        self.assertIn(f"LOGIC {section_run.ISSUE_LOGIC} ", card)
        self.assertIn(" ".join(issue.split()), card)
        attempt = current(self.work, "weight")
        task = task_of(attempt)
        self.assertEqual("fill_failed", task["origin"])
        self.assertEqual(section_run.ISSUE_LOGIC, task["logic"])
        proposal = json.loads((attempt / "proposal.json").read_text())
        self.assertEqual(issue, proposal["limitations"][0]["issue"])
        return saved

    def test_the_laptop_fault_without_the_fix_gives_the_issue_card_and_goes_on(self):
        with laptop_fault(fixed=False):
            code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertNotIn("FAIL", text)
        self.assertNotIn("stopped safely", text)
        self.assertIn(f"flag  There is an issue with weight: {FINGERPRINT}", lines)
        self.assert_issue_card(lines)
        self.assertIn("SUR: 0 approved, 7 skipped, 7 unresolved, 0 open", text)

    def test_the_laptop_fault_with_the_fix_gives_the_weight_card(self):
        # The other direction of the number fix in a real run: the integer
        # weights give the normal weight card, which [a] approves.
        with laptop_fault(fixed=True):
            code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual([], issue_lines(lines))
        self.assertRegex(text, r"sum of weights \(whole file\) +6\.00")
        self.assertIn("weight approved", text)
        self.assertEqual("weight", rf.shown_cards(lines)[-3])

    def test_a_clean_run_shows_no_issue(self):
        code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual([], issue_lines(lines))
        self.assertNotIn(section_run.ISSUE_LOGIC, text)
        self.assertIsNone(task_of(current(self.work, "weight")).get("origin"))

    def test_an_error_of_another_type_shows_the_safe_line_and_no_value(self):
        with fault_at_fingerprint(TypeError(f"invented row value {VALUE}")):
            code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assert_issue_card(lines, section_run.ISSUE_REASON.format(
            message="The SUR run failed safely (TypeError)."))
        self.assertNotIn(VALUE, text)
        attempt = current(self.work, "weight")
        for path in attempt.iterdir():
            self.assertNotIn(VALUE, path.read_text(encoding="utf-8"), path.name)

    def test_s_on_the_issue_card_gives_the_card_agent_the_whole_message(self):
        # A message longer than 300 characters. The words are invented.
        # CHANGED (2026-11-14, card text has no limit): the comment said that
        # other unresolved cards keep 300 characters. Now every card keeps
        # the whole reason. The asserts do not change.
        message = "The invented check could not finish. " * 12
        message = " ".join(message.split())
        self.assertGreater(len(message), 400)
        script = self.script()
        script.talk_with = lambda opening, first: []
        with fault_at_fingerprint(proposal_runtime.ProposalRuntimeError(message)):
            # [s], then Enter ends the talk, and the card comes back for [k].
            # CHANGED (2026-11-12, chat box first): [s] opens the chat box
            # first, so the answers hold one more "" after "s": the Enter
            # in the empty first box, which starts the resolve turn. The
            # second "" ends the talk, as before, and the checks are as
            # before. Owner, 2026-11-12: "it doesnt let me ask a
            # question... it just auto-prompts for me".
            code, lines, held = self.sur(script, *BEFORE_WEIGHT, "s", "", "", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        issue = section_run.ISSUE_REASON.format(message=message)
        self.assert_issue_card(lines, issue)
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(1, len(talks))
        opening = talks[0]["opening"]
        self.assertEqual("fill_failed", opening["card"]["origin"])
        self.assertEqual(issue, opening["card"]["reason"])
        self.assertEqual(issue, opening["resolve"]["issues"][0])

    def test_an_issue_card_that_cannot_show_lets_the_agent_go_on(self):
        # Every weight report fails, so the issue card fails too. The run
        # writes one issue card, says so in one dim line, and goes on.
        def every_weight_report(value):
            return isinstance(value, dict) and value.get("checker_version") == 1 \
                and value.get("variable") == "weight"

        with fault_at_fingerprint(proposal_runtime.ProposalRuntimeError(FINGERPRINT),
                                  when=every_weight_report):
            code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(1, len(issue_lines(lines)))
        self.assertIn(" ".join(section_run.ISSUE_LAST.format(
            variable="weight", code="SUR").split()), " ".join(text.split()))
        self.assertEqual(["weight_q", "survey"], rf.shown_cards(lines)[-2:])
        self.assertNotIn("weight", rf.shown_cards(lines))
        attempts = sorted((self.work / "variables" / "weight" / "attempts").iterdir())
        self.assertEqual(1, sum("fill-failed" in item.name for item in attempts))
        self.assertEqual("fill_failed", task_of(current(self.work, "weight"))["origin"])

    def test_a_gateway_fault_still_stops_the_run(self):
        class GatewayError(Exception):
            def __init__(self):
                super().__init__("Error code: 500")
                self.status_code = 500

        with fault_at_fingerprint(GatewayError):
            code, lines, _held = self.sur(self.script(), *BEFORE_WEIGHT, "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn("the gateway gave HTTP 500", text)
        self.assertEqual([], issue_lines(lines))
        self.assertNotIn("weight_q", rf.shown_cards(lines))
        self.assertIsNone(task_of(current(self.work, "weight")).get("origin"))

    def test_escape_and_ctrl_c_still_stop_the_run(self):
        for error, expected in (
                (lambda: escape_keys.Escaped(threading.current_thread()), 1),
                (KeyboardInterrupt, section_run.INTERRUPTED)):
            with self.subTest(expected=expected):
                with fault_at_fingerprint(error):
                    code, lines, _held = self.sur(self.script(), *BEFORE_WEIGHT,
                                                  "k", "k", "k")
                self.assertEqual(expected, code, "\n".join(lines))
                self.assertEqual([], issue_lines(lines))
                self.assertNotIn("weight_q", rf.shown_cards(lines))
                self.assertIsNone(task_of(current(self.work, "weight")).get("origin"))

    def test_a_group_member_with_an_issue_gets_its_own_card(self):
        # The constants are one group card. An error in the check of year
        # takes year out of the group: the group card shows the other four,
        # and the issue card of year shows at the place of year (3/14),
        # after the countrycode card (2/14).
        def year_result(value):
            return isinstance(value, dict) and value.get("checker_version") == 1 \
                and value.get("variable") == "year" and value.get("status") == "pass"

        with fault_at_fingerprint(proposal_runtime.ProposalRuntimeError(FINGERPRINT),
                                  when=year_result):
            code, lines, held = self.sur(self.script(), "k", "k", *BEFORE_WEIGHT[1:],
                                         "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(1, len(issue_lines(lines, "year")))
        shown = rf.shown_cards(lines)
        self.assertEqual([rf.CONSTANTS_CARD, "countrycode", "year"], shown[:3])
        self.assertIn("Survey & ID (SUR) 1,4-6/14 - harmonization, survname, vermast,",
                      lines)
        self.assertIn("year skipped for now", text)
        self.assertEqual("fill_failed", task_of(current(self.work, "year"))["origin"])
        self.assertIn("weight", shown)

    def test_a_failed_fill_with_a_note_gives_the_issue_card(self):
        # A run that pauses at the first card leaves the find and the fills.
        code, lines, _held = self.sur(self.script())
        self.assertEqual(2, code, "\n".join(lines))
        # An [s] fill of weight with a note that stops inside its request:
        # its attempt holds the note and no proposal.
        def stop(_opening):
            raise KeyboardInterrupt

        stopping = self.script()
        stopping.fill = stop
        payload = section_run._load_or_build_payload(self.survey, section="SUR")
        find = questionnaire_extract.load_saved_find(self.survey, payload, section="SUR")
        with self.assertRaises(KeyboardInterrupt):
            section_session.run_section_fill(
                self.survey, payload, section="SUR", variables=["weight"], find=find,
                runner_factory=stopping.factory, review_feedback=NOTE)
        stopped = current(self.work, "weight")
        self.assertFalse((stopped / "proposal.json").exists())
        # The rerun fills weight again with the note, and that fill fails.
        real_fill = section_session.run_section_fill
        calls = []

        def fill(survey, payload, *, section, variables, review_feedback=None, **options):
            calls.append((tuple(variables), review_feedback))
            if review_feedback is not None:
                raise RuntimeError(f"invented fill fault {VALUE}")
            return real_fill(survey, payload, section=section, variables=variables,
                             review_feedback=review_feedback, **options)

        code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "k", "k", "k",
                                     fill=fill)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual([(("weight",), NOTE)], calls)
        saved = self.assert_issue_card(lines, section_run.ISSUE_REASON.format(
            message="The SUR run failed safely (RuntimeError)."), model=False)
        self.assertEqual(stopped, saved)
        self.assertEqual(NOTE, task_of(saved).get("human_review_feedback"))
        self.assertNotIn(VALUE, text)
        # The issue card names that attempt. It holds no proposal, so the
        # next run makes no free retry, and the issue card stays.
        issue = current(self.work, "weight")
        self.assertEqual(stopped.name, task_of(issue)["model_attempt"])
        code, lines, held = self.sur(self.script(), "k", "", fill=fill)
        self.assertEqual(issue, current(self.work, "weight"))
        self.assertEqual([(("weight",), NOTE)], calls)

    # CHANGED (2026-10-30, card issue, check round 1): the saved work of the
    # card stays. An error after a decision keeps the decision, and a short
    # error before a decision gives the card again on the next run (free).

    def test_an_error_after_the_approval_keeps_the_approval(self):
        import approved_columns  # noqa: PLC0415
        real_adopt = approved_columns.adopt
        faults = []

        def adopt(survey, payload, attempt, **options):
            # A short error after [a] on weight: a file that another
            # program holds. The message is invented.
            if Path(attempt).parent.parent.name == "weight" and not faults:
                faults.append(attempt)
                raise run_common.RunError("The weight proposal is not readable JSON.")
            return real_adopt(survey, payload, attempt, **options)

        with mock.patch.object(approved_columns, "adopt", adopt):
            code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(1, len(faults), text)
        self.assertEqual([], held)
        self.assertIn("weight approved", text)
        flags = issue_lines(lines)
        self.assertEqual(1, len(flags), text)
        self.assertEqual(
            "flag  There is an issue with weight: The weight proposal is not readable JSON.",
            lines[flags[0]])
        self.assertEqual(f"Saved work: {faults[0]}", lines[flags[0] + 1])
        # No issue card: the approved attempt stays current, and the next
        # cards show.
        approved = current(self.work, "weight")
        self.assertEqual(Path(faults[0]), approved)
        self.assertTrue((approved / "approval.json").is_file())
        self.assertIsNone(task_of(approved).get("origin"))
        self.assertEqual([], [item.name for item in approved.parent.iterdir()
                              if "fill-failed" in item.name])
        self.assertNotIn(section_run.ISSUE_LOGIC, text)
        self.assertEqual(["weight", "weight_q", "survey"], rf.shown_cards(lines)[-3:])
        # The same command again, with no error: the approval is used, with
        # no card and no request.
        script = self.script()
        code, lines, held = self.sur(script, "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], issue_lines(lines))
        self.assertNotIn("weight", rf.shown_cards(lines))
        self.assertRegex(text, r"weight +approved, SUR run")
        self.assertIn("SUR: 1 approved", text)
        self.assertEqual([], script.sessions)
        self.assertEqual(approved, current(self.work, "weight"))

    def test_a_short_error_gives_the_card_again_on_the_next_run(self):
        error = proposal_runtime.ProposalRuntimeError(FINGERPRINT)
        with fault_at_fingerprint(error, when=once()):
            code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "k", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        saved = self.assert_issue_card(lines)
        issue = current(self.work, "weight")
        self.assertEqual(saved.name, task_of(issue)["model_attempt"])
        # The same command again, with no error: the weight card of the
        # saved proposal shows at once, and [a] approves it. No request runs.
        script = self.script()
        code, lines, held = self.sur(script, "a", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual([], issue_lines(lines))
        self.assertEqual(["weight"], rf.shown_cards(lines))
        self.assertNotIn(section_run.ISSUE_LOGIC, text)
        self.assertIn("weight approved", text)
        self.assertEqual([], script.sessions)
        self.assertEqual(saved, current(self.work, "weight"))
        self.assertTrue((saved / "approval.json").is_file())
        self.assertTrue(issue.is_dir())

    def test_an_error_that_stays_gives_the_issue_card_again(self):
        error = proposal_runtime.ProposalRuntimeError(FINGERPRINT)
        with fault_at_fingerprint(error):
            self.sur(self.script(), *BEFORE_WEIGHT, "k", "k", "k")
            first = current(self.work, "weight")
            saved = first.parent / task_of(first)["model_attempt"]
            script = self.script()
            code, lines, held = self.sur(script, "k", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        flags = issue_lines(lines)
        self.assertEqual(1, len(flags), text)
        self.assertEqual(f"Saved work: {saved}", lines[flags[0] + 1])
        self.assertEqual(["weight"], rf.shown_cards(lines))
        again = current(self.work, "weight")
        self.assertNotEqual(first, again)
        self.assertEqual("fill_failed", task_of(again)["origin"])
        self.assertEqual(saved.name, task_of(again)["model_attempt"])
        self.assertEqual([], script.sessions)

    def test_an_issue_card_set_to_missing_stays(self):
        # The other direction of the retry: [m] on the issue card is a
        # decision of the person, so the next run keeps it.
        error = proposal_runtime.ProposalRuntimeError(FINGERPRINT)
        with fault_at_fingerprint(error, when=once()):
            code, lines, held = self.sur(self.script(), *BEFORE_WEIGHT, "m", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held, "\n".join(lines))
        issue = current(self.work, "weight")
        self.assertEqual("fill_failed", task_of(issue)["origin"])
        self.assertEqual("missing", proposal_review.inspect_attempt(issue).decision)
        script = self.script()
        code, lines, held = self.sur(script, "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("weight", rf.shown_cards(lines))
        self.assertEqual(issue, current(self.work, "weight"))
        self.assertEqual([], script.sessions)


# ---------------------------------------------------------------------------
# The whole run (cards at the end) and the saved attempt of the laptop.
# ---------------------------------------------------------------------------


class WholeRunIssueTests(rf.RunCase):
    def script(self):
        script = rf.RunScript()
        script.find_columns["weight"] = ["weight"]
        script.proposals["weight"] = lambda opening: weight_retained()
        return script

    def run_all(self, script, *answers):
        ask, lines, held = self.answers(*answers)
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        return code, lines, held

    def test_the_issue_card_shows_at_its_place_and_the_later_agents_go_on(self):
        with laptop_fault(fixed=False):
            code, lines, held = self.run_all(self.script(), *rf.card_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # Every card shows in card order, the weight card included.
        self.assertEqual(rf.card_names(), rf.shown_cards(lines))
        flags = issue_lines(lines)
        self.assertEqual(1, len(flags))
        # CHANGED (2026-11-12, section 10): the line names 10 agents. It
        # named 9. The owner added the agent Secondary activity.
        cards = lines.index(survey_run.CARDS_LINE.format(count=10))
        self.assertGreater(flags[0], cards)
        self.assertTrue(lines[flags[0] + 1].startswith("Saved work: "))
        title = next(index for index, line in enumerate(lines)
                     if line.endswith(" - weight"))
        self.assertGreater(title, flags[0])
        self.assertIn(ISSUE, " ".join(" ".join(lines[title:]).split()))
        self.assertNotIn("agent stopped", text)
        self.assertEqual("fill_failed", task_of(current(self.work, "weight"))["origin"])
        self.assertIn("lstatus approved", text)

    def test_a_short_error_gives_the_weight_card_on_the_next_whole_run(self):
        # CHANGED (2026-10-30, card issue, check round 1): the free retry in
        # the whole run. The first run gets one short error at the weight
        # check and gives the issue card. The next run shows the weight card
        # of the saved proposal at its place, and [a] approves it.
        error = proposal_runtime.ProposalRuntimeError(FINGERPRINT)
        with fault_at_fingerprint(error, when=once()):
            code, lines, held = self.run_all(self.script(), *rf.card_answers())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, len(issue_lines(lines)))
        issue = current(self.work, "weight")
        saved = issue.parent / task_of(issue)["model_attempt"]
        self.assertIsNone(task_of(saved).get("origin"))
        script = self.script()
        code, lines, held = self.run_all(script, "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual([], issue_lines(lines))
        self.assertEqual(["weight"], rf.shown_cards(lines))
        # CHANGED (2026-11-12, section 10): the line names 10 agents. It
        # named 9. The owner added the agent Secondary activity.
        cards = lines.index(survey_run.CARDS_LINE.format(count=10))
        title = next(index for index, line in enumerate(lines)
                     if line.endswith(" - weight"))
        self.assertGreater(title, cards)
        self.assertIn("weight approved", text)
        self.assertEqual(saved, current(self.work, "weight"))
        self.assertEqual([], script.sessions)

    def laptop_attempt(self):
        """The state that rc19 left on the laptop: the run stopped at the
        fingerprint of the weight result. A Ctrl-C at the same place leaves
        the same files. It returns the answers of the next run."""
        answers = rf.card_answers()
        before = answers[:rf.card_names().index("weight")]
        with laptop_fault(fixed=False), fault_at_fingerprint(KeyboardInterrupt):
            code, lines, held = self.run_all(self.script(), *before)
        self.assertEqual(survey_run.INTERRUPTED, code, "\n".join(lines))
        self.assertEqual([], held)
        attempt = current(self.work, "weight")
        self.assertEqual({"acceptance.json", "proposal.json", "task.json"},
                         {item.name for item in attempt.iterdir()})
        self.assertEqual("execution", proposal_review.inspect_attempt(attempt).next_action)
        self.assertIsNone(task_of(attempt).get("origin"))
        return answers[len(before):], attempt

    def test_the_saved_attempt_gets_the_weight_card_after_the_update(self):
        rest, saved = self.laptop_attempt()
        rest[0] = "a"
        script = self.script()
        with laptop_fault(fixed=True):
            code, lines, held = self.run_all(script, *rest)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(rf.card_names()[rf.card_names().index("weight"):],
                         rf.shown_cards(lines))
        self.assertEqual([], issue_lines(lines))
        self.assertIn("weight approved", text)
        self.assertEqual(saved, current(self.work, "weight"))
        # The saved proposal shows; no new fill and no new find ran.
        self.assertEqual([], script.sessions)

    def test_the_saved_attempt_gets_the_issue_card_when_the_fault_stays(self):
        rest, saved = self.laptop_attempt()
        script = self.script()
        with laptop_fault(fixed=False):
            code, lines, held = self.run_all(script, *rest)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(rf.card_names()[rf.card_names().index("weight"):],
                         rf.shown_cards(lines))
        flags = issue_lines(lines)
        self.assertEqual(1, len(flags))
        self.assertEqual(f"Saved work: {saved}", lines[flags[0] + 1])
        self.assertTrue((saved / "proposal.json").is_file())
        self.assertEqual("fill_failed", task_of(current(self.work, "weight"))["origin"])
        self.assertEqual([], script.sessions)


if __name__ == "__main__":
    unittest.main()
