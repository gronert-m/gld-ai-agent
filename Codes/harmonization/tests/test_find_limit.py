"""The find limit: 20 requests for a section find, 200 for tier 1 (2026-10-20).

Added (2026-10-20, find limit). Owner, 2026-10-20: "Set find limit to 200,
then tier 1 find should be way more like 200", then "20* and tier 1 200".
The find of a section and the questionnaire read of LS (the find of an LS
run) get 20 requests (session_limits.MAX_READ_REQUESTS). The tier 1 find
gets 200 (session_limits.TIER1_FIND_REQUESTS). session_limits.find_requests
gives the find limit of an agent. Before, every find had the one limit of
10. The fills keep their limits (JOB 20, TIER1 20, the others 10), and the
card talk and the export keep 10. The stop after 3 requests with no
progress and the soft read budget stay.

The payloads are the invented payloads of geo_fixtures, of
test_section_session and of the tier 1 payload builder fixture. Every
question, column and value is invented. The runners are scripted, so no
model call and no network call happen. Each rule is tested in both
directions.

CHANGED (2026-10-20, find limit, fix): TheRealRunnerTests drive the real
readiness_chat runner on the fake model clients of protocol_fakes, with no
network. The scripted geo.BatchRunner has no cap of tool rounds in one
turn, but the real transports stopped a turn after
readiness_chat.MAX_TOOL_ROUNDS (24) requests. So a tier 1 find stopped at
24 requests and never got its last-request notice. Now the round cap of a
turn follows the request limit of the session when that limit is higher.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import protocol_fakes as pf  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import readiness_chat as rc  # noqa: E402
import resume_scan  # noqa: E402
import run_selection  # noqa: E402
import run_start  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_job_fill_limit as jobs  # noqa: E402
import test_questionnaire_extract as read_tests  # noqa: E402
import test_run_plan_page as plan_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
import test_tier_one_sessions as tier_tests  # noqa: E402

TEN = 10
FIND = 20
TIER1_FIND = 200
# readiness_chat.MAX_TOOL_ROUNDS: the round cap of one turn of the chat.
TURN_ROUNDS = 24


def searches(count):
    """``count`` requests that each search the questionnaire for a new text,
    so each request is progress and the stall rule never stops the find."""
    return [[("search_questionnaire", {"query": f"invented query {number}"})]
            for number in range(1, count + 1)]


def agent(code):
    return run_selection.agent_for(code)


class OverRunner(geo.BatchRunner):
    """A scripted runner that reports one request more than its limit, so
    the session takes the stop of a limit that the runner passed."""

    def usage(self):
        return {"requests": self.max_requests + 1}


def over_factory(holder, requests):
    def build(_provider, system, tools, dispatch, *, observer=None):
        runner = OverRunner(system, tools, dispatch, observer, requests)
        holder.append(runner)
        return runner
    return build


class TheLimitTests(unittest.TestCase):
    """session_limits: the find limit of each agent and the counts."""

    def test_the_tier1_find_gets_200_and_every_other_find_20(self):
        self.assertEqual(TIER1_FIND, session_limits.TIER1_FIND_REQUESTS)
        self.assertEqual(FIND, session_limits.MAX_READ_REQUESTS)
        self.assertEqual(TIER1_FIND, session_limits.find_requests("TIER1"))
        for code in schema_catalog.AGENT_CODES:
            with self.subTest(code=code):
                self.assertEqual(FIND, session_limits.find_requests(code))
        # The other direction: only the exact code TIER1 gets 200.
        self.assertEqual(FIND, session_limits.find_requests(None))
        self.assertEqual(FIND, session_limits.find_requests("tier1"))
        self.assertEqual(FIND, session_limits.find_requests(qx.EXTRACT_FIND_SECTION))

    def test_the_function_reads_the_constants(self):
        with mock.patch.object(session_limits, "TIER1_FIND_REQUESTS", 150):
            self.assertEqual(150, session_limits.find_requests("TIER1"))
            self.assertEqual(FIND, session_limits.find_requests("GEO"))
        with mock.patch.object(session_limits, "MAX_READ_REQUESTS", 7):
            self.assertEqual(TIER1_FIND, session_limits.find_requests("TIER1"))
            self.assertEqual(7, session_limits.find_requests("GEO"))

    def test_the_other_sessions_keep_their_limits(self):
        self.assertEqual(TEN, session_limits.MAX_SESSION_REQUESTS)
        self.assertEqual(TEN, session_limits.MAX_EXPORT_REQUESTS)
        self.assertEqual(TEN, session_limits.MAX_TALK_REQUESTS)
        self.assertEqual(TEN, session_limits.MAX_FILL_REQUESTS)
        self.assertEqual(TEN, session_limits.MAX_MODEL_REQUESTS_PER_ATTEMPT)
        self.assertEqual(TEN, card_conversation.MAX_TALK_REQUESTS)
        self.assertEqual(TEN, card_conversation.CardConversation.REQUEST_LIMIT)
        self.assertEqual(20, session_limits.fill_requests("JOB"))
        self.assertEqual(20, session_limits.fill_requests("TIER1"))
        for code in schema_catalog.AGENT_CODES:
            if code != "JOB":
                with self.subTest(code=code):
                    self.assertEqual(TEN, session_limits.fill_requests(code))

    def test_the_stall_stop_and_the_read_budget_stay(self):
        self.assertEqual(3, section_session.MAX_CONSECUTIVE_NO_PROGRESS)
        self.assertEqual(60_000, session_limits.FILE_READ_BUDGET_CHARS)

    def test_the_counts_take_the_find_limit_of_each_agent(self):
        # A find of 20 and a fill of 10; LS adds a model find after a read
        # with no question; JOB has a fill of 20; tier 1 has 200 + 20 + 20.
        # CHANGED (2026-10-21, tier 1 in one run): tier 1 has two fills of 20
        # (schema_catalog.TIER1_FILLS), so it counts 240, and 40 with a saved
        # find. The assertions were 220 (TIER1_FIND + 20) and 20. The whole
        # run (300) does not change.
        # CHANGED (2026-10-28, second look): each fill also counts the user
        # lens (LENS, 2) and one second look with the fill limit of the agent
        # (session_limits.after_fill_requests). The assertions were FIND +
        # TEN, 2 * FIND + TEN, FIND + 20, TIER1_FIND + 20 + 20 (twice), 300
        # and 40. Each new value is the old value plus LENS and the fill
        # limit for each fill, so no assertion is weaker. Owner, 2026-10-28:
        # "Yes, good Lets try to do everything".
        lens = session_limits.LENS_REQUESTS
        self.assertEqual(FIND + TEN + lens + TEN,
                         session_limits.max_requests([agent("GEO")]))
        self.assertEqual(2 * FIND + TEN + lens + TEN,
                         session_limits.max_requests([agent("LS")]))
        self.assertEqual(FIND + 20 + lens + 20,
                         session_limits.max_requests([agent("JOB")]))
        self.assertEqual(TIER1_FIND + 2 * (20 + lens + 20),
                         session_limits.max_requests([agent("TIER1")]))
        # CHANGED (2026-11-12, section 10): 460. It was 418. The agent
        # Secondary activity adds a find (20), a fill (10), the user lens (2)
        # and a second look (10).
        self.assertEqual(460, session_limits.max_requests())
        # A saved find counts no find; the two fills stay.
        tier = agent("TIER1")
        self.assertEqual(TIER1_FIND + 2 * (20 + lens + 20),
                         session_limits.requests_left([tier], {}, ()))
        self.assertEqual(84, session_limits.requests_left([tier], {}, {"TIER1"}))
        self.assertEqual(0, session_limits.requests_left(
            [tier], {"TIER1": tier.variables}, ()))

    def test_the_retry_line_names_the_find_limit(self):
        def line(*failed):
            return run_start.retry_cost(failed)

        self.assertEqual("Billable: 1 find of at most 200 requests, then the "
                         "fill of its cards.",
                         line(resume_scan.FailedFind("TIER1", "x", ("age",))))
        self.assertEqual("Billable: 1 find of at most 20 requests, then the "
                         "fill of its cards.",
                         line(resume_scan.FailedFind("GEO", "x", ("urban",))))
        self.assertEqual("Billable: 1 questionnaire read of at most 20 requests, "
                         "then the fill of its cards.",
                         line(resume_scan.FailedFind("LS", "x", ("lstatus",),
                                                     read=True)))


class TheFindRunTests(unittest.TestCase):
    """A scripted find of a section (GEO) and of tier 1 (TIER1) on the
    invented GEO payload, written for each section."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)

    def find(self, section, requests, *, factory=geo.factory):
        build = jobs.write_payload(self, section, geo.GEO)
        runners: list = []
        try:
            found = qx.find_or_load(self.root, build, section=section,
                                    runner_factory=factory(runners, requests),
                                    say=lambda *_: None, dim=lambda *_: None)
        except section_session.SectionSessionError as error:
            return error, runners[0]
        return found, runners[0]

    def test_a_tier1_find_makes_its_11th_request(self):
        found, runner = self.find("TIER1", [*searches(TEN + 1),
                                            [(qx.FIND_TOOL, geo.good_find())]])
        self.assertEqual(geo.good_find(), found)
        self.assertEqual(TIER1_FIND, runner.max_requests)
        self.assertEqual(TEN + 2, runner.requests)

    def test_a_tier1_find_stops_at_200(self):
        error, runner = self.find("TIER1", searches(TIER1_FIND + 5))
        self.assertIsInstance(error, section_session.SectionSessionError)
        self.assertIn("The find gave no valid result.", str(error))
        self.assertEqual((TIER1_FIND, TIER1_FIND),
                         (runner.requests, runner.max_requests))
        session = runner.dispatch.__self__
        self.assertEqual("the agent sent no submission in 200 requests; it "
                         "used its 200-request limit", session.failure_reason())

    def test_a_section_find_makes_its_11th_request(self):
        found, runner = self.find("GEO", [*searches(TEN + 1),
                                          [(qx.FIND_TOOL, geo.good_find())]])
        self.assertEqual(geo.good_find(), found)
        self.assertEqual((TEN + 2, FIND), (runner.requests, runner.max_requests))

    def test_a_section_find_stops_at_20(self):
        error, runner = self.find("GEO", searches(TIER1_FIND))
        self.assertIsInstance(error, section_session.SectionSessionError)
        self.assertEqual((FIND, FIND), (runner.requests, runner.max_requests))
        self.assertEqual("the agent sent no submission in 20 requests; it "
                         "used its 20-request limit",
                         runner.dispatch.__self__.failure_reason())

    def test_three_requests_with_no_progress_still_stop_a_tier1_find(self):
        error, runner = self.find("TIER1", [[("no_such_tool", {})]] * TIER1_FIND)
        self.assertIsInstance(error, section_session.SectionSessionError)
        self.assertEqual(section_session.MAX_CONSECUTIVE_NO_PROGRESS,
                         runner.requests)
        self.assertEqual(TIER1_FIND, runner.max_requests)

    def test_the_stop_text_names_the_limit_of_the_session(self):
        for section, limit in (("TIER1", TIER1_FIND), ("GEO", FIND)):
            with self.subTest(section=section):
                error, _runner = self.find(section, searches(1),
                                           factory=over_factory)
                self.assertEqual(f"The find exceeded its {limit}-request limit.",
                                 str(error))


def real_factory(holder, transport, steps):
    """A runner factory that builds the real readiness_chat runner on the
    fake model client of protocol_fakes. ``holder`` gets one triple
    (runner, client, session) for each runner."""
    client = pf.make_client(transport, steps)

    def build(_provider, system, tools, dispatch, *, observer=None):
        runner = pf.build_runner(transport, client, system, tools, dispatch)
        if observer is not None:
            runner.set_observer(observer)
        holder.append((runner, client, dispatch.__self__))
        return runner
    return build


def user_texts(transport, request):
    """The user text of the new items of one fake request, as one string."""
    return " ".join(text for kind, text in pf.tail(transport, request)
                    if kind == "user")


class TheRealRunnerTests(unittest.TestCase):
    """The find on the real readiness_chat runner (protocol_fakes, no
    network): the round cap of one turn no longer stops a tier 1 find at
    24 requests, and a section find still stops at 20."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        patcher = mock.patch.dict(os.environ, {
            "GLD_USAGE_LEDGER": str(self.root / "fake-usage-ledger.json")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def find(self, section, steps, transport="chat"):
        # A new survey folder for each find, so no find loads the saved
        # find of an earlier one.
        session_tests.SectionSessionCase.setUp(self)
        build = jobs.write_payload(self, section, geo.GEO)
        holder: list = []
        try:
            found = qx.find_or_load(
                self.root, build, section=section,
                runner_factory=real_factory(holder, transport, steps),
                say=lambda *_: None, dim=lambda *_: None)
        except section_session.SectionSessionError as error:
            return error, holder[0]
        return found, holder[0]

    def test_the_chat_keeps_its_cap_of_24(self):
        self.assertEqual(TURN_ROUNDS, rc.MAX_TOOL_ROUNDS)
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                client = pf.make_client(
                    transport, [[("list_problems", {})]] * (TURN_ROUNDS + 5))
                runner = pf.build_runner(transport, client, "system", [],
                                         lambda name, _args: f"{name} answered")
                reply = runner.run_turn("go")
                self.assertEqual(TURN_ROUNDS, runner.request_count())
                self.assertIn(f"paused after {TURN_ROUNDS} tool rounds", reply)

    def test_the_round_cap_follows_a_higher_limit_only(self):
        control = rc.RequestControl()
        self.assertEqual(TURN_ROUNDS, rc._turn_rounds(None))
        self.assertEqual(TURN_ROUNDS, rc._turn_rounds(control))
        for limit, rounds in ((TEN, TURN_ROUNDS), (FIND, TURN_ROUNDS),
                              (TURN_ROUNDS, TURN_ROUNDS),
                              (TURN_ROUNDS + 1, TURN_ROUNDS + 1),
                              (TIER1_FIND, TIER1_FIND)):
            with self.subTest(limit=limit):
                control.configure(max_requests=limit)
                self.assertEqual(rounds, rc._turn_rounds(control))
        control.configure(max_requests=None)
        self.assertEqual(TURN_ROUNDS, rc._turn_rounds(control))

    def test_a_tier1_find_makes_its_25th_request(self):
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                found, (runner, client, _session) = self.find(
                    "TIER1", [*searches(TURN_ROUNDS + 6),
                              [(qx.FIND_TOOL, geo.good_find())]], transport)
                self.assertEqual(geo.good_find(), found)
                self.assertEqual(TURN_ROUNDS + 7, runner.request_count())
                self.assertEqual(TURN_ROUNDS + 7, client.accepted)
                self.assertEqual([], client.rejections)

    def test_a_tier1_find_stops_at_200_with_the_notice(self):
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                error, (runner, client, session) = self.find(
                    "TIER1", searches(TIER1_FIND + 5), transport)
                self.assertIsInstance(error, section_session.SectionSessionError)
                self.assertIn("The find gave no valid result.", str(error))
                self.assertEqual(TIER1_FIND, runner.request_count())
                self.assertEqual(TIER1_FIND, client.accepted)
                self.assertEqual("the agent sent no submission in 200 requests; "
                                 "it used its 200-request limit",
                                 session.failure_reason())
                notice = session.TEXTS["last_request"]
                self.assertIn(notice, user_texts(transport, client.requests[-1]))
                self.assertNotIn(notice,
                                 user_texts(transport, client.requests[-2]))

    def test_a_section_find_goes_past_10_and_stops_at_20(self):
        found, (runner, _client, _session) = self.find(
            "GEO", [*searches(TEN + 1), [(qx.FIND_TOOL, geo.good_find())]])
        self.assertEqual(geo.good_find(), found)
        self.assertEqual(TEN + 2, runner.request_count())
        error, (runner, client, session) = self.find(
            "GEO", searches(TIER1_FIND))
        self.assertIsInstance(error, section_session.SectionSessionError)
        self.assertEqual((FIND, FIND), (runner.request_count(), client.accepted))
        self.assertEqual("the agent sent no submission in 20 requests; it "
                         "used its 20-request limit", session.failure_reason())
        self.assertIn(session.TEXTS["last_request"],
                      user_texts("chat", client.requests[-1]))


class TheReadRunTests(unittest.TestCase):
    """A scripted questionnaire read of LS on the invented payload of the
    session tests."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.work = self.root / "Work" / "harmonization"
        folder = self.root / "payload"
        folder.mkdir()
        (folder / "shared.json").write_text(json.dumps(self.shared))
        (folder / "task.json").write_text(json.dumps(self.task))
        self.payload = SimpleNamespace(
            revision="a" * 64, shared_path=folder / "shared.json",
            task_paths={"lstatus": folder / "task.json"})

    def read(self, requests, *, factory=geo.factory):
        runners: list = []
        with mock.patch.object(qx, "_harmonization_root", return_value=self.work):
            try:
                extract = qx.read_or_load(self.root, self.payload,
                                          runner_factory=factory(runners, requests),
                                          say=lambda *_: None)
            except section_session.SectionSessionError as error:
                return error, runners[0]
        return extract, runners[0]

    def test_the_read_goes_past_10(self):
        extract, runner = self.read([*searches(TEN + 2),
                                     [(qx.TOOL_NAME, read_tests.good_extract())]])
        self.assertEqual(read_tests.good_extract(), extract)
        self.assertEqual((TEN + 3, FIND), (runner.requests, runner.max_requests))

    def test_the_read_stops_at_20(self):
        error, runner = self.read(searches(TIER1_FIND))
        self.assertIsInstance(error, section_session.SectionSessionError)
        self.assertIn("The questionnaire read gave no valid extract.", str(error))
        self.assertEqual((FIND, FIND), (runner.requests, runner.max_requests))
        self.assertEqual("the agent sent no submission in 20 requests; it "
                         "used its 20-request limit",
                         runner.dispatch.__self__.failure_reason())

    def test_the_stop_text_names_20(self):
        error, _runner = self.read(searches(1), factory=over_factory)
        self.assertEqual("The questionnaire read exceeded its 20-request limit.",
                         str(error))


class TheTierPayloadTests(unittest.TestCase):
    """The real tier 1 payload: the find gets 200 and the fill keeps 20."""

    def setUp(self):
        tier_tests.TierOneSessionTests.setUp(self)

    def test_the_tier1_find_gets_200_and_its_fill_20(self):
        names = ("age", "minlaborage", "lstatus", "empstat")
        build = tier_tests.TierOneSessionTests.build(self, names)
        find = tier_tests.TierOneSessionTests.find(names)
        runners: list = []
        found = qx.find_or_load(self.survey, build, section="TIER1",
                                runner_factory=geo.factory(runners, [
                                    [(qx.FIND_TOOL, find)]]),
                                say=lambda *_: None, dim=lambda *_: None)
        self.assertEqual(find, found)
        self.assertEqual(TIER1_FIND, runners[0].max_requests)
        self.assertEqual(1, runners[0].requests)
        _result, fill_runners = tier_tests.TierOneSessionTests.fill(
            self, build, ["age"], [[geo.call("age", tier_tests.run_fixtures
                                             .age_retained())]], find=found)
        self.assertEqual(20, fill_runners[0].max_requests)


class TheTalkTests(jobs.FillCase):
    """[s] on a GEO card keeps MAX_TALK_REQUESTS (10)."""

    SECTION = "GEO"
    VARIABLES = geo.GEO

    def test_a_card_talk_keeps_10(self):
        variable = geo.GEO[0]
        inputs = section_session.fill_inputs(self.root, self.build,
                                             section="GEO", names=[variable])
        attempt_root = (inputs.harmonization_root / "variables" / variable
                        / "attempts" / f"t1-{variable}")
        runners: list = []
        session = card_conversation.CardConversation(
            card_facts={"variable": variable}, card_attempt="a1",
            message="Read the columns again and tell me what you see.",
            shared_payload=inputs.shared, task_payloads=inputs.tasks,
            questionnaire_paths=inputs.questionnaire_paths,
            categorical_profiles=inputs.categorical,
            find=jobs.find_of([variable]), variables=[variable],
            attempt_roots={variable: attempt_root},
            request_log_path=inputs.log_path, batch_id="t1",
            output_root=inputs.harmonization_root,
            runner_factory=geo.factory(runners, jobs.progress_reads(FIND)),
            documents=inputs.documents)
        session.ask("Read the columns again and tell me what you see.")
        self.assertEqual(TEN, runners[0].max_requests)
        self.assertEqual(TEN, runners[0].requests)
        self.assertTrue(session.limit_reached)


class ThePageTests(unittest.TestCase):
    """The plan pages name the new limits and the new maximum."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        self.survey = fx.build_survey(self.root, "prepped")

    def page(self, section=None):
        code, text = plan_tests.page_text(
            self.root, self.survey, self.schema, "plain", section=section,
            whole_run=section is None)
        self.assertEqual(0, code, text)
        return " ".join(word for word in text.split() if word != fx.CLOCK)

    def test_the_whole_run_page_counts_300(self):
        # CHANGED (2026-10-28, second look): the maximum holds the user lens
        # and the second look after each fill, 300 + 9 x 2 + (8 x 10 + 20) =
        # 418. It asserted "at most 300". The test keeps its name, and it
        # also refuses the old value now. Owner, 2026-10-28: "Yes, good Lets
        # try to do everything".
        text = self.page()
        # CHANGED (2026-11-12, section 10): 460. It was 418. The agent
        # Secondary activity adds a find (20), a fill (10), the user lens (2)
        # and a second look (10).
        self.assertIn("at most 460 requests in all for harmonization sessions",
                      text)
        self.assertNotIn("at most 200 requests in all", text)
        self.assertNotIn("at most 300 requests in all", text)

    def test_the_tier1_page_names_200_and_240(self):
        # CHANGED (2026-10-21, tier 1 in one run): tier 1 has one find of 200
        # and two fills of 20, so its page says 240 for three sessions, and
        # the fill row names two sessions. The test was named
        # ..._200_and_220, and it expected "At most 220 requests for these
        # two harmonization sessions." and "One session, at most 20
        # requests. [s] on a card".
        # CHANGED (2026-10-28, second look): the line counts the user lens
        # and the second look after each fill: 200 + 2 x (20 + 2 + 20) =
        # 284. It asserted "At most 240 requests for these three
        # harmonization sessions."
        text = self.page("TIER1")
        self.assertIn("At most 284 requests for these harmonization sessions: one "
                      "find, two fills, and a user lens and a second look after each "
                      "fill.", text)
        self.assertIn("One session, at most 200 requests, the PDFs attached once.",
                      text)
        self.assertIn("Two sessions, one after the other, at most 20 requests "
                      "each. [s] on a card", text)

    def test_the_section_pages_name_20_for_the_find(self):
        text = self.page("GEO")
        self.assertIn("One session, at most 20 requests, the PDFs attached once.",
                      text)
        self.assertIn("One session, at most 10 requests. [s] on a card", text)
        self.assertNotIn("at most 200 requests", text)
        text = self.page("LS")
        self.assertIn("one questionnaire read of at most 20 requests", text)


if __name__ == "__main__":
    unittest.main()
