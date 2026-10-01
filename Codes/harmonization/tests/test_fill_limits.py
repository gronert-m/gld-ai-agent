"""The cards of the variables that a stopped fill did not reach (B4a item 5).

Added (2026-10-01, B4a item 5). Owner, 2026-10-01: "we need to know if the
variable is missing because its not looked at." Approved spec, item 5: "When
a fill stops at its request limit or after 3 requests with no progress, each
open variable's card says so, and the agent's end line says that the limit
was reached."

A variable whose slot is still open when the fill stops gets the card
fill_stopped: "not looked at" with no submission, and "not finished" after a
submission. The receipt status stays "failed", so a rerun does not repeat
the fill by itself.

The fixtures are the invented GEO payload of test_section_fill, the invented
section run of test_section_run and the invented industry run of
test_classification_run. Every column, code and label is invented. The
runners are scripted, so no model call and no network call happen. Each
rule is tested in both directions.
"""
from __future__ import annotations

import dataclasses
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
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_classification_run as classification_tests  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_unresolved_card as card_tests  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402

LIMIT = section_session.MAX_FILL_REQUESTS
NOT_LOOKED_LIMIT = f"not looked at: the fill reached its {LIMIT}-request limit"
NOT_LOOKED_STALL = ("not looked at: the fill stopped after 3 requests with no "
                    "progress")
NOT_FINISHED_LIMIT = f"not finished: the fill reached its {LIMIT}-request limit"


def reads(*columns):
    """One request per column, each one read of its profile."""
    return [[fill_tests.read([column])] for column in columns]


class TheTextsTests(unittest.TestCase):
    def test_the_four_texts_come_from_the_constants(self):
        self.assertEqual("not looked at: the fill reached its 4-request limit",
                         section_session.fill_stop_logic("request_limit", False))
        self.assertEqual("not looked at: the fill stopped after 3 requests with "
                         "no progress",
                         section_session.fill_stop_logic("no_progress", False))
        self.assertEqual("not finished: the fill reached its 4-request limit",
                         section_session.fill_stop_logic("request_limit", True))
        self.assertEqual("not finished: the fill stopped after 3 requests with no "
                         "progress",
                         section_session.fill_stop_logic("no_progress", True))

    def test_the_logic_line_of_the_card(self):
        proposal = unresolved("urban")
        self.assertEqual((NOT_FINISHED_LIMIT, False), review.unresolved_logic(
            proposal, {"origin": "fill_stopped", "logic": NOT_FINISHED_LIMIT}))
        # Without the logic text, the card has the default line.
        self.assertEqual(("not looked at: the fill stopped", False),
                         review.unresolved_logic(proposal,
                                                 {"origin": "fill_stopped"}))
        # The other direction: fill_failed keeps its line.
        self.assertEqual(("the fill gave no valid proposal", False),
                         review.unresolved_logic(proposal, {"origin": "fill_failed",
                                                            "logic": "ignored"}))


class StoppedFillTests(fill_tests.SectionFillCase):
    """The fill session: the stop, the open variables and the receipts."""

    def failure(self, variable, batch="b1"):
        return json.loads((self.attempt(variable, batch) / "failure.json")
                          .read_text(encoding="utf-8"))

    def test_four_reads_reach_the_request_limit(self):
        result, runners = self.fill(reads("Region", "Urban_Rural", "income",
                                          "hhid", "pid"))
        self.assertEqual(LIMIT, runners[0].requests)
        self.assertEqual("request_limit", result.stop)
        self.assertEqual({name: NOT_LOOKED_LIMIT for name in geo.BATCH},
                         result.stopped)
        for name in geo.BATCH:
            failure = self.failure(name)
            self.assertEqual(("failed", "request_limit", False),
                             (failure["status"], failure["stop"],
                              failure["looked_at"]))
            # The reason stays as before.
            self.assertEqual("The agent sent no proposal for this variable.",
                             result.failed[name])

    def test_three_stalled_requests_win_over_the_limit(self):
        same = [fill_tests.read(["Region"])]
        result, runners = self.fill([same] * 5)
        self.assertEqual(LIMIT, runners[0].requests)
        # The fourth request is the third with no progress, and also the
        # request limit: the stall wins.
        self.assertEqual("no_progress", result.stop)
        self.assertEqual({name: NOT_LOOKED_STALL for name in geo.BATCH},
                         result.stopped)
        self.assertEqual("no_progress", self.failure("urban")["stop"])

    def test_a_submission_that_needs_a_repair_is_not_finished(self):
        bad = geo.urban_recode(urban_target=2)
        result, _runners = self.fill([[geo.call("urban", bad)],
                                      *reads("Region", "Urban_Rural", "income")])
        self.assertEqual("request_limit", result.stop)
        self.assertEqual(NOT_FINISHED_LIMIT, result.stopped["urban"])
        self.assertEqual(NOT_LOOKED_LIMIT, result.stopped["subnatid1"])
        self.assertTrue(self.failure("urban")["looked_at"])
        self.assertFalse(self.failure("subnatid1")["looked_at"])

    def test_a_closed_variable_is_not_stopped(self):
        # A malformed submission closes its slot, so urban is not "not looked
        # at", while the open subnatid1 is.
        closed = [(fill_tests.SUBMIT, {"variable": "urban",
                                       "proposal": "not an object"})]
        result, _runners = self.fill([closed, *reads("Region", "Urban_Rural",
                                                     "income")],
                                     variables=["urban", "subnatid1"])
        self.assertEqual("request_limit", result.stop)
        self.assertNotIn("urban", result.stopped)
        self.assertIn("urban", result.failed)
        self.assertNotIn("stop", self.failure("urban"))
        self.assertEqual(NOT_LOOKED_LIMIT, result.stopped["subnatid1"])

    def test_an_early_end_of_the_turn_has_no_stop(self):
        result, runners = self.fill([[geo.call("subnatid1", geo.subnatid1_recode())]])
        self.assertEqual(1, runners[0].requests)
        self.assertIsNone(result.stop)
        self.assertEqual({}, result.stopped)
        self.assertEqual(["survey", "urban"], sorted(result.failed))
        self.assertNotIn("stop", self.failure("urban"))
        self.assertNotIn("looked_at", self.failure("urban"))

    def test_a_fill_that_closes_every_variable_at_the_limit_has_no_stop(self):
        result, runners = self.fill([*reads("Region", "Urban_Rural", "income"),
                                     self.three_good()])
        self.assertEqual(LIMIT, runners[0].requests)
        self.assertEqual(sorted(geo.BATCH), sorted(result.accepted))
        self.assertIsNone(result.stop)
        self.assertEqual({}, result.stopped)


class ReadingRunner:
    """The find answer of test_section_run.Script for the find, and a
    geo_fixtures.BatchRunner that only reads for each fill."""

    def __init__(self, columns=("Region", "Urban_Rural", "age", "weight", "q_work")):
        self.script = run_tests.Script()
        self.requests = reads(*columns)
        self.fills: list = []

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if any(tool.get("name") == "submit_section_find" for tool in tools):
            return run_tests.ScriptedRunner(self.script, dispatch, observer)
        runner = geo.BatchRunner(system, tools, dispatch, observer, self.requests)
        self.fills.append(runner)
        return runner


class StoppedCardTests(unittest.TestCase):
    """The section run: the cards, the end line and the receipt path."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def task(self, variable):
        return json.loads((self.case.current(variable) / "task.json")
                          .read_text(encoding="utf-8"))

    def test_the_cards_and_the_end_line_say_not_looked_at(self):
        runner = ReadingRunner()
        code, lines = self.case.run_section(runner, "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, len(runner.fills))
        self.assertEqual(LIMIT, runner.fills[0].requests)
        self.assertIn("flag  GEO proposals received: 0 of 2. The fill reached its "
                      "4-request limit.", lines)
        for variable in run_tests.GEO:
            card = "\n".join(card_tests.card_of(lines, variable))
            self.assertIn(NOT_LOOKED_LIMIT, card_tests.logic(
                card_tests.card_of(lines, variable)))
            self.assertIn("needed: A fill that reaches this variable ([s] on the "
                          "card).", card)
            self.assertIn("limit: Not looked at: the fill reached its 4-request "
                          "limit.", card)
            self.assertIn(review.UNRESOLVED_FLAG, card)
            task = self.task(variable)
            self.assertEqual(("fill_stopped", NOT_LOOKED_LIMIT),
                             (task["origin"], task["logic"]))
        self.assertIn("GEO: 0 approved, 0 skipped, 2 unresolved, 0 open", text)

    def test_a_fill_that_submits_keeps_the_done_line(self):
        # The other direction: a fill with every proposal keeps its end line
        # and its cards.
        code, lines = self.case.run_section(run_tests.Script(), "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("ok    GEO proposals received: 2 of 2", lines)
        self.assertNotIn("request limit", text)
        self.assertNotIn("not looked at", text)

    def test_a_fill_that_skips_a_variable_keeps_fill_failed(self):
        script = run_tests.Script()
        script.skip_fill = {"urban"}
        code, lines = self.case.run_section(script, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("ok    GEO proposals received: 1 of 2", lines)
        self.assertEqual("fill_failed", self.task("urban")["origin"])
        self.assertNotIn("not looked at", text)

    def test_s_on_the_card_with_a_stopped_fill(self):
        runner = ReadingRunner()
        code, lines = self.case.run_section(runner, "k", "s", run_tests.NOTE, "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(2, len(runner.fills))
        self.assertIn("flag  No revised urban proposal: the fill reached its "
                      "4-request limit.", lines)
        self.assertEqual(("fill_stopped", NOT_LOOKED_LIMIT),
                         (self.task("urban")["origin"], self.task("urban")["logic"]))

    def test_a_stopped_receipt_gives_the_card_with_no_request(self):
        runner = ReadingRunner()

        def fill_then_stop(*args, **options):
            # A Ctrl-C after the receipts and before the cards.
            section_session.run_section_fill(*args, **options)
            raise KeyboardInterrupt

        code, lines = self.case.run_section(runner, fill=fill_then_stop)
        self.assertEqual(130, code, "\n".join(lines))
        for variable in run_tests.GEO:
            self.assertIsNone(self.task(variable).get("origin"))
            failure = json.loads((self.case.current(variable) / "failure.json")
                                 .read_text(encoding="utf-8"))
            self.assertEqual("request_limit", failure["stop"])
        code, lines = self.case.run_section(None, "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        for variable in run_tests.GEO:
            self.assertEqual(("fill_stopped", NOT_LOOKED_LIMIT),
                             (self.task(variable)["origin"],
                              self.task(variable)["logic"]))
            self.assertIn(NOT_LOOKED_LIMIT, card_tests.logic(
                card_tests.card_of(lines, variable)))

    def test_a_failed_receipt_with_no_stop_keeps_fill_failed(self):
        # The other direction of the receipt path.
        script = run_tests.Script()
        script.skip_fill = {"urban"}

        def fill_then_stop(*args, **options):
            section_session.run_section_fill(*args, **options)
            raise KeyboardInterrupt

        code, _lines = self.case.run_section(script, fill=fill_then_stop)
        self.assertEqual(130, code)
        code, lines = self.case.run_section(None, "a", "k")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual("fill_failed", self.task("urban")["origin"])


class DeriveAfterStopTests(classification_tests.ClassificationRunCase):
    """CHECKER K1: a fill_stopped card of industrycat10 still lets code derive
    it from the approved industrycat_isic and isic_version."""

    def run_stopped(self, answers):
        """The IND agent with a fill that the model leaves without an
        industrycat10 proposal and that stops at its request limit."""
        self.script.proposals.pop("industrycat10")

        def fill_that_stops(*args, **options):
            result = section_session.run_section_fill(*args, **options)
            return dataclasses.replace(
                result, stop="request_limit",
                stopped={name: section_session.fill_stop_logic("request_limit",
                                                                False)
                         for name in result.failed})

        ask, lines, asked = classification_tests.policy(answers)
        screen = plan_page.Screen(say=lines.append, ask=ask)
        code = section_run.run_agent(self.survey, "IND", screen=screen,
                                     state=self.state,
                                     runner_factory=self.script.factory,
                                     fill=fill_that_stops)
        return code, classification_tests.text_of(lines), asked

    def test_the_derivation_runs_after_a_stopped_fill(self):
        code, text, _asked = self.run_stopped(
            classification_tests.TheIndustryRunTests.ANSWERS)
        self.assertEqual("done", code, text)
        self.assertIn("IND proposals received: 1 of 2. The fill reached its "
                      "4-request limit.", text)
        task = self.task("industrycat10")
        self.assertEqual("code_built", task["origin"])
        card = self.card(text, "industrycat10")
        self.assertIn("computed by code", card)
        self.assertIn("industrycat10 from industrycat_isic (isic_4)", card)
        self.assertEqual([1, None, 10, None],
                         self.state.approved.column("industrycat10"))

    def test_without_the_detailed_code_the_stopped_card_stays(self):
        code, text, _asked = self.run_stopped({"industrycat_isic": ["k"],
                                               "industrycat10": ["k"]})
        self.assertEqual("done", code, text)
        self.assertEqual("fill_stopped", self.task("industrycat10")["origin"])
        self.assertIn(NOT_LOOKED_LIMIT, self.card(text, "industrycat10"))


if __name__ == "__main__":
    unittest.main()
