"""A gateway error is an interruption, and the rerun repeats it (B4a item 2).

Added (2026-10-01, B4a item 2). Owner (the investigation fixes 1 and 2,
approved with "yes approve"): "A 429, 500, 502, 503 or 504, a connection
error or a timeout is saved as an interruption, not as a model failure, so
the rerun repeats the interrupted fill by itself. The stop line names the
agent, the step and the HTTP status, and says "Run the command again to
retry it."" The approved defaults: "retry a server error once at once,
inside the request ceiling; a gateway error in a find stops the run, in
place of the D5 unresolved cards".

A fake error class with ``status_code = 500`` stands in for the gateway, as
the openai errors carry ``status_code``. The fixtures are the whole-run
fixture of run_fixtures, the GEO fixture of test_section_run, the fill
fixture of test_section_fill and the lstatus fixture of
test_audit_fix_regressions. Every name, value and label is invented. No
model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import progress  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import survey_run  # noqa: E402
import test_audit_fix_regressions as audit  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_section_run as geo_run  # noqa: E402



class GatewayError(Exception):
    """The stand-in of a gateway error: an error with a status code."""

    def __init__(self, status: int = 500) -> None:
        super().__init__(f"Error code: {status}")
        self.status_code = status


def stop_line(agent: str, step: str, status: int = 500) -> str:
    return (f"flag  The {agent} {step} stopped: the gateway gave HTTP {status}. "
            "Run the command again to retry it.")


class FaultScript(rf.RunScript):
    """The whole-run script, with one gateway error in one session.

    ``fault`` is (message type, section or None, the variables that the
    fill submits before the error). Each session records the server
    retries that it set."""

    def __init__(self, fault=None, **options) -> None:
        super().__init__(**options)
        self.fault = fault

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return FaultRunner(self, dispatch, observer)


class FaultRunner(rf.ScriptedRunner):
    def set_server_retries(self, count):
        self.record["server_retries"] = count

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        kind = opening["message_type"]
        fault = self.script.fault
        if fault is None or fault[0] != kind \
                or (fault[1] is not None and fault[1] != opening.get("section")):
            return super().run_turn(text, retry_text=retry_text)
        self.script.fault = None
        self.record.update(opening=opening, kind=kind,
                           section=opening.get("section"))
        keep = fault[2]
        if keep:
            calls = [call for call in self.script.fill(opening)
                     if call[1]["variable"] in keep]
            self.record["requests"] += 1
            for name, arguments in calls:
                self.record["replies"].append(
                    json.loads(str(self.dispatch(name, arguments))))
            self.observer({"request_no": self.record["requests"],
                           "status": "completed", "input_tokens": 1000,
                           "output_tokens": 200,
                           "tool_calls": [name for name, _ in calls],
                           "outcomes": ["dispatched"] * len(calls),
                           "empty_reply": False, "elapsed_seconds": 0.1})
        raise GatewayError(500)


class TheRetrySetupTests(rf.RunCase):
    """Test 1: every session of the run sets one server retry."""

    def test_each_session_sets_the_server_retry(self) -> None:
        script = FaultScript()
        ask, lines, held = self.answers(*rf.card_answers())
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        kinds = {record["kind"] for record in script.sessions}
        # CHANGED (2026-10-05, option B): the set held
        # "harmonization_specialist_task", the lstatus session. The LS fill
        # fills lstatus now, so the run has no such session. The lstatus
        # review, option B: "It removes the own loop ... of lstatus."
        self.assertEqual({"section_find_task", "section_fill_task",
                          "questionnaire_read_task"}, kinds)
        for record in script.sessions:
            with self.subTest(kind=record["kind"], section=record.get("section")):
                self.assertEqual(session_limits.SERVER_RETRIES,
                                 record.get("server_retries"))
        self.assertEqual(1, session_limits.SERVER_RETRIES)


class TheFillReceiptTests(fill_tests.SectionFillCase):
    """Test 2: run_section_fill saves a gateway error as an interruption."""

    def failing_fill(self, raised):
        runners: list = []

        def build(_provider, system, tools, dispatch, *, observer=None):
            class FailAfterSubmit(geo.BatchRunner):
                def run_turn(self, text, *, retry_text=None):
                    super().run_turn(text, retry_text=retry_text)
                    raise raised

            runner = FailAfterSubmit(system, tools, dispatch, observer,
                                     [[geo.call("subnatid1", geo.subnatid1_recode())]])
            runners.append(runner)
            return runner

        with self.assertRaises(type(raised)):
            section_session.run_section_fill(
                self.root, self.build, section="GEO",
                variables=list(geo.BATCH), find=geo.batch_find(),
                batch_id=f"b-{type(raised).__name__}", runner_factory=build)
        return f"b-{type(raised).__name__}"

    def receipt(self, variable, batch):
        return json.loads((self.attempt(variable, batch) / "failure.json")
                          .read_text(encoding="utf-8"))

    def test_a_server_error_is_an_interruption(self) -> None:
        batch = self.failing_fill(GatewayError(500))
        accepted = self.attempt("subnatid1", batch)
        self.assertTrue((accepted / "proposal.json").is_file())
        self.assertTrue((accepted / section_session.ACCEPTANCE_RECEIPT).is_file())
        for variable in ("survey", "urban"):
            with self.subTest(variable=variable):
                failure = self.receipt(variable, batch)
                self.assertEqual("interrupted", failure["status"])
                self.assertEqual("gateway", failure["interruption"])
                self.assertEqual("HTTP 500", failure["gateway_status"])
                self.assertFalse(failure["proposal_saved"])

    def test_another_error_is_a_failure_and_a_ctrl_c_has_no_gateway(self) -> None:
        batch = self.failing_fill(RuntimeError("an invented local fault"))
        failure = self.receipt("urban", batch)
        self.assertEqual("failed", failure["status"])
        self.assertNotIn("interruption", failure)
        self.assertNotIn("gateway_status", failure)
        batch = self.failing_fill(KeyboardInterrupt())
        failure = self.receipt("urban", batch)
        self.assertEqual("interrupted", failure["status"])
        self.assertNotIn("interruption", failure)


class TheLstatusReceiptTests(unittest.TestCase):
    """Test 3: run_variable_agent (the lstatus session), the same three
    cases.

    CHANGED (2026-10-05, option B): the session is run_variable_agent for
    lstatus. section_session.run_lstatus_pilot, which called it, is gone
    with the pilot loop; the receipts are the code of run_variable_agent."""

    def setUp(self) -> None:
        self.case = audit.LstatusAuditRegressionTests(
            methodName="test_transport_failure_and_interrupt_preserve_accepted_artifacts")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.build = self.case._persisted_build()
        self.proposal = self.case._valid_proposal()

    def run_failing(self, attempt_id: str, raised: BaseException) -> dict:
        proposal = self.proposal

        def runner_factory(_provider, _system, _tools, dispatch, *, observer=None):
            class FailingAfterAcceptance(audit._InertRunner):
                def run_turn(self, text, *, retry_text=None):
                    super().run_turn(text, retry_text=retry_text)
                    raise raised

            def submit(tool_dispatch):
                tool_dispatch(proposal_transport.TOOL_NAME,
                              {"variable": "lstatus", "proposal": proposal})

            return FailingAfterAcceptance(dispatch, observer, submit)

        with self.assertRaises(type(raised)):
            section_session.run_variable_agent(
                self.case.survey, self.build, variable="lstatus",
                attempt_id=attempt_id, runner_factory=runner_factory)
        attempt = (self.case.survey / "Work" / "harmonization" / "variables"
                   / "lstatus" / "attempts" / attempt_id)
        self.assertTrue((attempt / "proposal.json").is_file())
        return json.loads((attempt / "failure.json").read_text(encoding="utf-8"))

    def test_the_three_cases(self) -> None:
        failure = self.run_failing("gateway-500", GatewayError(500))
        self.assertEqual(("interrupted", "gateway", "HTTP 500"),
                         (failure["status"], failure["interruption"],
                          failure["gateway_status"]))
        failure = self.run_failing("local-fault", RuntimeError("invented"))
        self.assertEqual("failed", failure["status"])
        self.assertNotIn("interruption", failure)
        failure = self.run_failing("ctrl-c", KeyboardInterrupt())
        self.assertEqual("interrupted", failure["status"])
        self.assertNotIn("interruption", failure)


class TheWholeRunTests(rf.RunCase):
    """Tests 4 to 6: the stop line, no D5 cards and the rerun."""

    def run_all(self, script, *answers):
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=factory)
        return code, lines, held

    def before(self, card: str) -> list[str]:
        return rf.card_answers()[:rf.card_names().index(card)]

    def failure(self, variable: str) -> dict:
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text(encoding="utf-8"))
        return json.loads((self.work / pointer["attempt_ref"] / "failure.json")
                          .read_text(encoding="utf-8"))

    def test_a_server_error_in_the_geo_fill_and_the_rerun(self) -> None:
        script = FaultScript(fault=("section_fill_task", "GEO", ("subnatid1",)))
        code, lines, held = self.run_all(script, *self.before("subnatid1"))
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        # CHANGED (2026-10-26, cards at the end): the GEO fill runs before
        # the first card, so the stop comes before any card and every answer
        # stays. The assertion was [] (the cards before subnatid1 took the
        # answers). Owner, 2026-10-26: "all the variable cards would just
        # happen in the end".
        self.assertEqual(self.before("subnatid1"), held)
        self.assertEqual([], rf.shown_cards(lines))
        self.assertIn(stop_line("GEO", "fill"), lines)
        self.assertNotIn("failed safely", text)
        self.assertNotIn(survey_run.FAILED_MESSAGE, text)
        self.assertTrue(any(line.startswith("flag  TST_2024_LFS: ")
                            for line in lines), text)
        # urban gets no unresolved card: its receipt is an interruption.
        failure = self.failure("urban")
        self.assertEqual(("interrupted", "HTTP 500"),
                         (failure["status"], failure["gateway_status"]))
        self.assertIsNone(section_run._origin(
            self.work / json.loads((self.work / "variables" / "urban" / "current.json")
                                   .read_text(encoding="utf-8"))["attempt_ref"]))
        # The rerun repeats the interrupted fill for urban only.
        # CHANGED (2026-10-26, cards at the end): the rerun shows the cards
        # from the first one, because the first run showed none, so its
        # answers hold the cards before subnatid1 too. It had "a", "a". The
        # LS fill, which the stop left for the rerun, runs after the GEO fill;
        # the assertion was the fills ["GEO"].
        rerun = rf.RunScript()
        code, lines, _held = self.run_all(rerun, *self.before("subnatid1"), "a", "a")
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        first = rerun.sessions[0]
        self.assertEqual(("section_fill_task", "GEO"), (first["kind"], first["section"]))
        self.assertEqual(["urban"], [task["variable"]
                                     for task in first["opening"]["tasks"]["variables"]])
        self.assertEqual(["GEO", "LS"], rerun.sections("section_fill_task"))
        for code_name in ("SUR", "DEM", "GEO"):
            self.assertNotIn(code_name, rerun.sections("section_find_task"))
        # CHANGED (2026-10-02, card titles): the card titles are
        # "Geography (GEO) 1/2 - subnatid1" and "... 2/2 - urban", and were
        # "GLD HARMONIZATION - TST_2024_LFS - <variable>". Owner, 2026-10-02:
        # "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every variable?".
        self.assertIn(rf.plain_title(["subnatid1"]), lines)
        self.assertIn(rf.plain_title(["urban"]), lines)
        self.assertIn("subnatid1 approved", text)
        self.assertIn("urban approved", text)
        self.assertNotIn("the fill gave no valid proposal", text)
        total = sum(record["requests"] for record in rerun.sessions)
        self.assertIn(progress.count(total, "request"), text)

    def test_a_server_error_in_the_dem_find_stops_without_d5_cards(self) -> None:
        script = FaultScript(fault=("section_find_task", "DEM", ()))
        code, lines, _held = self.run_all(script, *self.before("age"))
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn(stop_line("DEM", "find"), lines)
        self.assertNotIn("gave no valid result", text)
        self.assertFalse((self.work / "variables" / "age" / "current.json").exists())
        # The rerun runs the DEM find.
        rerun = rf.RunScript()
        code, lines, _held = self.run_all(rerun)
        self.assertEqual(2, code, "\n".join(lines))
        self.assertEqual(("section_find_task", "DEM"),
                         (rerun.sessions[0]["kind"], rerun.sessions[0]["section"]))

    def test_an_invalid_find_still_gives_the_d5_cards(self) -> None:
        # The other direction: a find with no valid result is not a gateway
        # error, so its variables get the unresolved cards and the run goes on.
        script = rf.RunScript()
        script.find_fail = {"DEM"}
        # CHANGED (2026-10-27, check audit): the failed find asks the retry
        # question at once, and Enter ("") skips it. The skip line says that
        # the variables get unresolved cards, in place of the flag line of
        # find_failed that the test asserted. Owner, 2026-10-26: "Stop being
        # so anal". The property stays: no gateway stop, and the run goes on.
        code, lines, _held = self.run_all(script, "", *self.before("age"))
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("flag  " + section_run.FIND_AGAIN_LEAD.format(agent="DEM"), lines)
        self.assertIn(section_run.FIND_AGAIN_SKIPPED, " ".join(text.split()))
        self.assertNotIn("stopped: the gateway", text)

    def test_a_server_error_in_the_ls_read_stops_with_no_full_pdfs(self) -> None:
        rf.approve_age(self)
        script = FaultScript(fault=("questionnaire_read_task", None, ()))
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because
        # [a] approves a review result at once. Owner, 2026-10-01: "Can we
        # also remove the checker in the output? we dont need that". The
        # spec: "The "Type reviewed" prompt goes away."
        ask, lines, _held = self.answers("a")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn(stop_line("LS", "questionnaire read"), lines)
        # CHANGED (2026-10-05, option B): the line of a failed read of the
        # lstatus session (lstatus_pilot.READ_FAILED_MESSAGE) is gone with
        # that session, so the check names its old text.
        self.assertNotIn(OLD_READ_FAILED, text)
        self.assertNotIn("gave no valid result", text)


# CHANGED (2026-10-05, option B): the class TheSessionReadTests is gone. It
# checked decision D5 for the read that the lstatus step started inside
# lstatus_pilot.run: a gateway error stopped the run before the session, and
# another error gave the session the full PDFs and one flag line. The
# lstatus step and its session are gone; the read of LS runs only in the
# find of the agent, where a gateway error stops the run
# (test_a_server_error_in_the_ls_read_stops_with_no_full_pdfs) and another
# error gives the find_failed cards (test_survey_run).
# The text of the old flag line, for the check that it never shows.
OLD_READ_FAILED = ("The questionnaire extract failed, so the full questionnaire "
                   "is attached.")


class TheReceiptRuleTests(unittest.TestCase):
    """Test 7 (decision D4) and test 8: the GEO section command."""

    def setUp(self) -> None:
        geo_run.SectionRunTests.setUp(self)

    def run_section(self, factory, *answers):
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=ask, runner_factory=factory)
        return code, lines

    def failing(self, raised):
        script = geo_run.Script()
        real = script.fill

        def fill(opening):
            raise raised

        script.fill = fill
        code, lines = self.run_section(script.factory)
        script.fill = real
        return code, lines

    def receipts(self):
        for variable in geo_run.GEO:
            pointer = json.loads((self.work / "variables" / variable / "current.json")
                                 .read_text(encoding="utf-8"))
            yield self.work / pointer["attempt_ref"] / "failure.json"

    def test_the_section_command_stops_with_the_same_line(self) -> None:
        code, lines = self.failing(GatewayError(503))
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn(stop_line("GEO", "fill", 503), lines)
        self.assertNotIn("stopped safely", text)
        # The other direction: a local fault keeps the safe-failure lines.
        geo_run.SectionRunTests.setUp(self)
        code, lines = self.failing(RuntimeError("an invented local fault"))
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn("The GEO run stopped safely before review was completed.", text)
        self.assertNotIn("stopped: the gateway", text)

    def test_the_last_group_of_the_section_command_flags_and_goes_on(self) -> None:
        """Added (2026-10-28, the section run). The section command runs with
        its prerequisites (harmonize.py). The error of its last group ended
        the run with the FAIL line and "stopped safely", and its open
        variables got no card. Now it flags and goes on, as an error of an
        agent of the whole run does."""
        def no_attempt(*_args, **_kwargs):
            raise RuntimeError("an invented local fault")

        lines: list[str] = []
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=lambda prompt: lines.append(prompt),
                               runner_factory=geo_run.Script().factory,
                               with_prerequisites=True, fill=no_attempt)
        text = "\n".join(lines)
        flat = " ".join(text.split())
        # (C) The FAIL line, then the dim line of the open variables with no
        # "next agent", because GEO is the last group. No stop line.
        self.assertEqual(0, code, text)
        self.assertIn("FAIL", text)
        self.assertNotIn("stopped safely", text)
        self.assertIn(f"The GEO agent stopped. {len(geo_run.GEO)} open variables got an "
                      "unresolved card, and the run goes on.", flat)
        self.assertNotIn("next agent", flat)
        # (W) Each GEO variable has an unresolved card fill_failed, with no
        # decision yet, and the end line counts it as open.
        for variable in geo_run.GEO:
            pointer = json.loads((self.work / "variables" / variable / "current.json")
                                 .read_text(encoding="utf-8"))
            attempt = self.work / pointer["attempt_ref"]
            task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
            self.assertEqual("fill_failed", task.get("origin"), task)
            self.assertEqual("open", review.outcome(attempt))
        self.assertIn(f"GEO: 0 approved, 0 skipped, 0 unresolved, {len(geo_run.GEO)} open",
                      flat)
        # (W) An error inside the fill session, which saved its failed
        # receipts, gives the line of the kept attempts, and the run goes on.
        geo_run.SectionRunTests.setUp(self)
        script = geo_run.Script()

        def fill(opening):
            raise RuntimeError("an invented local fault")

        script.fill = fill
        lines = []
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=lambda prompt: None,
                               runner_factory=script.factory, with_prerequisites=True)
        flat = " ".join(" ".join(lines).split())
        self.assertEqual(0, code, flat)
        self.assertIn("The GEO agent stopped. Its variables keep their cards, and the run "
                      "goes on.", flat)
        # (W) A gateway error still stops the command with its own line.
        geo_run.SectionRunTests.setUp(self)
        script = geo_run.Script()

        def gateway(opening):
            raise GatewayError(503)

        script.fill = gateway
        lines = []
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=lambda prompt: None,
                               runner_factory=script.factory, with_prerequisites=True)
        self.assertEqual(1, code, "\n".join(lines))
        self.assertNotIn("unresolved card, and the run goes on", " ".join(lines))

    def test_a_legacy_gateway_receipt_repeats_the_fill(self) -> None:
        code, _lines = self.failing(RuntimeError("an invented local fault"))
        self.assertEqual(1, code)
        for path in self.receipts():
            failure = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual("failed", failure["status"])
            failure["error_type"] = "InternalServerError"
            path.write_text(json.dumps(failure), encoding="utf-8")
        script = geo_run.Script()
        code, lines = self.run_section(script.factory, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        fills = [item for item in script.sessions
                 if item.get("kind") == "section_fill_task"]
        self.assertEqual(1, len(fills))
        self.assertEqual(list(geo_run.GEO), [task["variable"] for task in
                                             fills[0]["opening"]["tasks"]["variables"]])

    def test_a_failed_receipt_gives_the_card_with_no_request(self) -> None:
        code, _lines = self.failing(RuntimeError("an invented local fault"))
        self.assertEqual(1, code)
        for path in self.receipts():
            failure = json.loads(path.read_text(encoding="utf-8"))
            failure["error_type"] = "SectionSessionError"
            path.write_text(json.dumps(failure), encoding="utf-8")
        code, lines = self.run_section(geo_run.refuse, "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("the fill gave no valid proposal", text)
        self.assertIn("0 requests", text)

    def test_the_stop_text_without_a_step(self) -> None:
        state = section_run.RunState()
        self.assertEqual("The run stopped: the gateway gave a timeout. Run the "
                         "command again to retry it.",
                         section_run.gateway_stop_text(state, TimeoutError()))
        state.paid_step = ("JOB", "fill")
        self.assertEqual("The JOB fill stopped: the gateway gave HTTP 429. Run "
                         "the command again to retry it.",
                         section_run.gateway_stop_text(state, GatewayError(429)))
        self.assertIsNone(section_run.gateway_stop_text(state, RuntimeError("x")))
        # Decision D4: the receipt rule.
        self.assertTrue(section_run._failed_receipt(
            {"status": "failed", "error_type": "SectionSessionError"}))
        for error_type in ("InternalServerError", "RateLimitError",
                           "APIConnectionError", "APITimeoutError"):
            self.assertFalse(section_run._failed_receipt(
                {"status": "failed", "error_type": error_type}))
        self.assertFalse(section_run._failed_receipt(
            {"status": "interrupted", "error_type": "SectionSessionError"}))
        self.assertFalse(section_run._failed_receipt(None))


if __name__ == "__main__":
    unittest.main()
