"""Escape stops one variable of a fill (2026-10-06).

Added (2026-10-06, Escape stops one variable). Owner, 2026-10-05: "so lets
say the model is running for a variabel and i want this to stop. how do i
do taht", and 2026-10-06: "Yes, create a key to stop one variable".

While the paid fill of an agent runs, Escape asks which variable to stop.
The stopped slot closes: it refuses a later submission or repair, the next
tool reply tells the model, and the other variables go on. A request in
flight ends, and its log row stays. A stop starts no request. The stopped
variable gets the card person_stopped with [s] and [k], and a rerun treats
it as a skipped card. Ctrl-C still stops the run, and Escape in the [s]
conversation still stops one message.

The runners are scripted, or the real runner on a scripted gateway
(request_log_fakes). The keys are simulated (StopKeys) or a real
pseudo-terminal. A Ctrl-C is a real SIGINT to this process, or an answer
that raises KeyboardInterrupt at the question. No model call and no network
call happen. Each rule is tested in both directions. Every value is
invented.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import signal
import sys
import termios
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import escape_keys  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import request_log_fakes as gateway_fakes  # noqa: E402
import resume_scan  # noqa: E402
import run_common  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_card_talk_followups as talk_tests  # noqa: E402
import test_escape_keys as key_tests  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
from test_unresolved_card import card_of, logic, title_of  # noqa: E402

SUBMIT = proposal_transport.TOOL_NAME
REPAIR = proposal_transport.REPAIR_TOOL_NAME
REFUSAL = {"status": "refused", "reason": section_session.PERSON_STOP_REFUSAL}
# The marker of a scripted request whose Escape comes while it is in flight.
ESCAPE = "ESCAPE"
# The marker of a scripted request that the gateway lost: the runner gets
# the opening text again (retry_text, the _rehydrate of the session).
RETRY = "RETRY"
CTRL_C = talk_tests.CTRL_C
# CHANGED (2026-10-26, set to missing): [m] follows [k]. Owner, 2026-10-26:
# "a s k c and m for missing".
CARD_KEYS = "[s] spawn agent (billable)   [k] skip   [m] set to missing"
NOTE = "Use the region labels of the dataset."


def notice(variable):
    return section_session.PERSON_STOP_NOTICE.format(variable=variable)


class StopKeys:
    """A key source with no terminal, for escape_keys.watch. press() stands
    for the Escape key. press_and_wait() presses it and waits until the
    stop question ended (the watcher started the key source again), or
    until ``release`` is set. It counts its starts and its stops."""

    def __init__(self):
        self._pressed = threading.Event()
        self._changed = threading.Condition()
        self.active = False
        self.starts = self.stops = 0
        self.active_at_question: list[bool] = []

    def start(self):
        with self._changed:
            self.starts += 1
            self.active = True
            self._changed.notify_all()

    def stop(self):
        with self._changed:
            if self.active:
                self.stops += 1
            self.active = False

    def escape(self, timeout):
        if self._pressed.wait(timeout):
            self._pressed.clear()
            return True
        return False

    def press_and_wait(self, release=None, seconds=20.0):
        with self._changed:
            before = self.starts
        self._pressed.set()
        deadline = time.monotonic() + seconds
        with self._changed:
            while self.starts == before:
                if release is not None and release.is_set():
                    return
                left = deadline - time.monotonic()
                if left <= 0:
                    raise AssertionError("the stop question did not end")
                self._changed.wait(min(left, 0.05))


class StopBatchRunner(geo.BatchRunner):
    """The scripted batch runner of the fill tests. A request whose first
    item is ESCAPE counts first, then Escape comes while it is in flight
    (``keys.press_and_wait``), and then the calls of its reply run. The
    runner asks the stop rule of the session before each request and each
    call, as the real transport does."""

    keys: StopKeys | None = None

    def run_turn(self, text, *, retry_text=None):
        self.texts.append(text)
        for step in self.script:
            if self.should_stop() or self.requests >= self.max_requests:
                break
            self.requests += 1
            calls = list(step)
            if calls and calls[0] == RETRY:
                calls = calls[1:]
                self.texts.append(retry_text())
            if calls and calls[0] == ESCAPE:
                calls = calls[1:]
                self.keys.press_and_wait()
            outcomes, replies = [], []
            for name, arguments in calls:
                if self.should_stop():
                    replies.append({"status": "skipped"})
                    outcomes.append("skipped")
                    continue
                replies.append(json.loads(str(self.dispatch(name, arguments))))
                outcomes.append("dispatched")
            self.replies.append(replies)
            self.observer({
                "request_no": self.requests, "status": "completed",
                "input_tokens": self.tokens[0], "output_tokens": self.tokens[1],
                "tool_calls": [name for name, _ in calls], "outcomes": outcomes,
                "empty_reply": False, "elapsed_seconds": 0.1})
        return "done"


def stop_factory(holder, requests, keys):
    def build(_provider, system, tools, dispatch, *, observer=None):
        runner = StopBatchRunner(system, tools, dispatch, observer, requests)
        runner.keys = keys
        holder.append(runner)
        return runner
    return build


def answering(*names):
    """A stop question that stops ``names`` in order, one at each Escape
    (None: stop nothing). It records the open variables and the result."""
    held = list(names)
    seen: dict[str, list] = {"open": [], "stopped": [], "main": []}

    def question(open_names, stop):
        seen["open"].append(list(open_names))
        seen["main"].append(threading.current_thread() is threading.main_thread())
        name = held.pop(0) if held else None
        if name is not None:
            seen["stopped"].append((name, stop(name)))

    return question, seen


def read(column="Region"):
    return ("read_column_profiles", {"columns": [column]})


class FillCase(fill_tests.SectionFillCase):
    """The scripted batch of three slots (subnatid1, survey, urban)."""

    def run_fill(self, requests, question=None, *, variables=geo.BATCH,
                 keys=None, batch="b1"):
        runners: list = []
        keys = keys if keys is not None else StopKeys()
        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=list(variables),
            find=geo.batch_find(), batch_id=batch,
            runner_factory=stop_factory(runners, requests, keys),
            keys=keys if question is not None else None,
            stop_question=question)
        return result, runners[0], keys

    def failure(self, variable, batch="b1"):
        return json.loads((self.attempt(variable, batch) / "failure.json").read_text())

    def rows(self):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return rows


class TheFillStopTests(FillCase):
    """The fill session with the stop question (section_session)."""

    def test_a_stop_closes_one_slot_and_the_others_are_accepted(self):
        question, seen = answering("subnatid1")
        result, runner, keys = self.run_fill(
            [[ESCAPE, read()], self.three_good()], question)
        self.assertEqual([["subnatid1", "survey", "urban"]], seen["open"])
        self.assertEqual([("subnatid1", True)], seen["stopped"])
        # The question ran in the main thread with the key source stopped,
        # and the key source started again after it.
        self.assertEqual([True], seen["main"])
        self.assertEqual((2, 2, False), (keys.starts, keys.stops, keys.active))
        self.assertEqual(["survey", "urban"], sorted(result.accepted))
        self.assertEqual(("subnatid1",), result.by_person)
        self.assertEqual(section_session.PERSON_STOP_REASON,
                         result.failed["subnatid1"])
        self.assertEqual({}, result.stopped)
        self.assertIsNone(result.stop)
        # The submission of the stopped variable is refused; the other two
        # are accepted.
        submitted = runner.replies[1]
        self.assertEqual(REFUSAL, submitted[0])
        self.assertEqual(["accepted", "accepted"],
                         [reply["status"] for reply in submitted[1:]])
        # The receipt keeps the stop: status failed, so a rerun never fills
        # it again by itself.
        failure = self.failure("subnatid1")
        self.assertEqual(("failed", "person"),
                         (failure["status"], failure["stopped_by"]))
        self.assertNotIn("stop", failure)
        self.assertFalse((self.attempt("subnatid1") / "proposal.json").exists())
        self.assertNotIn("failure.json", [path.name for path in
                                          self.attempt("urban").iterdir()])

    def test_the_next_tool_reply_tells_the_model_once(self):
        question, _seen = answering("subnatid1")
        _result, runner, _keys = self.run_fill(
            [[ESCAPE, read(), read("Urban_Rural")], self.three_good()], question)
        first, second = runner.replies[0]
        # The reply that came after the stop carries the notice, once.
        self.assertEqual(notice("subnatid1"), first["notice"])
        self.assertIn("Region", json.dumps(first))
        self.assertNotIn("notice", second)
        self.assertTrue(all("notice" not in reply for reply in runner.replies[1]))

    def test_with_no_stop_no_reply_has_a_notice(self):
        # The other direction: Escape with Enter stops nothing.
        question, seen = answering(None)
        result, runner, _keys = self.run_fill(
            [[ESCAPE, read()], self.three_good()], question)
        self.assertEqual([], seen["stopped"])
        self.assertEqual(["subnatid1", "survey", "urban"], sorted(result.accepted))
        self.assertEqual((), result.by_person)
        self.assertTrue(all("notice" not in reply
                            for replies in runner.replies for reply in replies))

    def test_the_stopped_slot_refuses_a_later_submission_and_repair(self):
        question, _seen = answering("urban")
        repair = (REPAIR, {"variable": "urban", "base_revision": 1,
                           "patch": [{"op": "replace", "path": "/status",
                                      "value": "proposed"}]})
        result, runner, _keys = self.run_fill(
            [[ESCAPE, read()], [geo.call("urban", geo.urban_recode())],
             [repair], [geo.call("subnatid1", geo.subnatid1_recode())]],
            question)
        self.assertEqual(REFUSAL, runner.replies[1][0])
        self.assertEqual(REFUSAL, runner.replies[2][0])
        # The other direction: the open variable is accepted in the same fill.
        self.assertEqual("accepted", runner.replies[3][0]["status"])
        self.assertIn("subnatid1", result.accepted)
        self.assertNotIn("urban", result.accepted)
        self.assertFalse((self.attempt("urban") / "proposal.json").exists())

    # Added (2026-10-06, check round 2). The person answers while a
    # submission of urban runs. When that call ends, the worker thread can
    # take the lock of the slots again before the stop gets it. The test
    # makes that order sure: the stop takes the lock only after the repair
    # of urban reached the slots. The repair came after the answer, so it
    # is refused.
    def test_a_call_after_the_answer_is_refused_while_the_stop_waits(self):
        keys = StopKeys()
        waiting, repair_came = threading.Event(), threading.Event()
        calls = {"urban": 0}
        dispatch = section_session.VariableAgentSession.dispatch
        slot_call = section_session.SectionFillSession._slot_call
        held = section_session.SectionFillSession._slots_held

        def slow_dispatch(slot, name, arguments):
            if getattr(slot, "variable", None) == "urban" and name == SUBMIT \
                    and not isinstance(slot, section_session.SectionFillSession):
                calls["urban"] += 1
                if calls["urban"] == 1:
                    keys._pressed.set()
                    # The submission runs until the stop waits for the lock.
                    self.assertTrue(waiting.wait(20))
            return dispatch(slot, name, arguments)

        def marked_slot_call(session, name, arguments):
            if name == REPAIR and arguments.get("variable") == "urban":
                repair_came.set()
            return slot_call(session, name, arguments)

        def marked_held(session):
            waiting.set()
            repair_came.wait(20)
            return held(session)

        repair = (REPAIR, {"variable": "urban", "base_revision": 1,
                           "patch": [{"op": "replace",
                                      "path": "/construction/mapping/0/target",
                                      "value": 1}]})
        question, seen = answering("urban")
        with mock.patch.object(section_session.VariableAgentSession,
                               "dispatch", slow_dispatch), \
                mock.patch.object(section_session.SectionFillSession,
                                  "_slot_call", marked_slot_call), \
                mock.patch.object(section_session.SectionFillSession,
                                  "_slots_held", marked_held):
            result, runner, _keys = self.run_fill(
                [[geo.call("urban", geo.urban_recode(urban_target=2)), repair,
                  geo.call("subnatid1", geo.subnatid1_recode())]],
                question, variables=("subnatid1", "urban"), keys=keys)
        self.assertEqual([("urban", True)], seen["stopped"])
        replies = runner.replies[0]
        self.assertNotEqual("accepted", replies[0]["status"])
        self.assertEqual(REFUSAL, {key: value for key, value in replies[1].items()
                                   if key != "notice"})
        self.assertEqual(("urban",), result.by_person)
        self.assertFalse((self.attempt("urban") / "proposal.json").exists())
        # The other direction: the call of the open variable after the
        # answer is accepted.
        self.assertEqual("accepted", replies[2]["status"])
        self.assertEqual(["subnatid1"], sorted(result.accepted))

    # Added (2026-10-06, check round 1, item 2). Requests 2 and 3 repeat a
    # read, so they have no progress. The model sent the calls of request
    # 4 before it knew of the stop.
    STALLED = [[read()], [read()], [read()]]
    REPAIR_SUBNATID1 = (REPAIR, {"variable": "subnatid1", "base_revision": 1,
                                 "patch": []})

    def test_a_refusal_before_the_model_knew_does_not_stop_the_others(self):
        question, _seen = answering("subnatid1")
        result, runner, _keys = self.run_fill(
            [*self.STALLED,
             [ESCAPE, geo.call("subnatid1", geo.subnatid1_recode()),
              self.REPAIR_SUBNATID1],
             [geo.call("survey", geo.survey_unresolved()),
              geo.call("urban", geo.urban_recode())]], question)
        # The two refusals of request 4 do not count, and the first one
        # carries the notice.
        self.assertEqual({**REFUSAL, "notice": notice("subnatid1")},
                         runner.replies[3][0])
        self.assertEqual(REFUSAL, runner.replies[3][1])
        self.assertEqual(5, runner.requests)
        self.assertIsNone(result.stop)
        self.assertEqual({}, result.stopped)
        self.assertEqual(["survey", "urban"], sorted(result.accepted))
        self.assertEqual(("subnatid1",), result.by_person)

    def test_a_refusal_after_the_model_knew_counts_as_no_progress(self):
        # The other direction: the notice came in request 2. The
        # submissions of requests 3 and 4 count, so request 4 is the third
        # request with no progress, and the fill stops.
        question, _seen = answering("subnatid1")
        result, runner, _keys = self.run_fill(
            [[read()], [ESCAPE, read()],
             [geo.call("subnatid1", geo.subnatid1_recode())],
             [geo.call("subnatid1", geo.subnatid1_recode())],
             [geo.call("survey", geo.survey_unresolved()),
              geo.call("urban", geo.urban_recode())]], question)
        self.assertEqual(notice("subnatid1"), runner.replies[1][0]["notice"])
        self.assertEqual([REFUSAL], runner.replies[2])
        self.assertEqual([REFUSAL], runner.replies[3])
        self.assertEqual(4, runner.requests)
        self.assertEqual("no_progress", result.stop)
        self.assertEqual([], sorted(result.accepted))
        self.assertEqual(["survey", "urban"], sorted(result.stopped))

    def test_a_lost_chain_tells_the_model_again(self):
        # The notice came in request 2, and request 3 has no progress. The
        # gateway lost the chain before request 4, so its refusal tells the
        # model again and does not count. The others go on.
        question, _seen = answering("subnatid1")
        script = [[read()], [ESCAPE, read()], [read()],
                  [RETRY, geo.call("subnatid1", geo.subnatid1_recode())],
                  [geo.call("survey", geo.survey_unresolved()),
                   geo.call("urban", geo.urban_recode())]]
        result, runner, _keys = self.run_fill(script, question)
        self.assertEqual(2, len(runner.texts))
        self.assertEqual([REFUSAL], runner.replies[3])
        self.assertEqual(5, runner.requests)
        self.assertIsNone(result.stop)
        self.assertEqual(["survey", "urban"], sorted(result.accepted))
        # The other direction: with no lost chain, the same refusal is the
        # third request with no progress.
        script[3] = [geo.call("subnatid1", geo.subnatid1_recode())]
        question, _seen = answering("subnatid1")
        result, runner, _keys = self.run_fill(script, question, batch="b2")
        self.assertEqual(4, runner.requests)
        self.assertEqual("no_progress", result.stop)

    def test_a_variable_accepted_before_the_answer_is_not_stopped(self):
        # urban was accepted in request 1. The person stops it at the Escape
        # of request 2: stop() says no, and nothing changes.
        question, seen = answering("urban")
        result, _runner, _keys = self.run_fill(
            [[geo.call("urban", geo.urban_recode())], [ESCAPE, read()],
             [geo.call("subnatid1", geo.subnatid1_recode()),
              geo.call("survey", geo.survey_unresolved())]], question)
        self.assertEqual([["subnatid1", "survey"]], seen["open"])
        self.assertEqual([("urban", False)], seen["stopped"])
        self.assertEqual(["subnatid1", "survey", "urban"], sorted(result.accepted))
        self.assertEqual((), result.by_person)

    def test_a_stop_starts_no_request(self):
        # The same script with and without the stop: the stop of one of
        # three variables leaves the requests as they were.
        script = [[ESCAPE, read()], [read("Urban_Rural")], self.three_good()]
        question, _seen = answering("survey")
        _result, runner, _keys = self.run_fill(script, question)
        self.assertEqual(3, runner.requests)
        question, _seen = answering(None)
        _result, runner, _keys = self.run_fill(script, question, batch="b2")
        self.assertEqual(3, runner.requests)

    def test_the_stop_of_the_last_open_variable_ends_the_fill(self):
        question, seen = answering("urban")
        result, runner, _keys = self.run_fill(
            [[ESCAPE, read()], [geo.call("urban", geo.urban_recode())],
             [read("Urban_Rural")]], question, variables=("urban",))
        self.assertEqual([["urban"]], seen["open"])
        # The request in flight ended, and no request came after the stop.
        self.assertEqual(1, runner.requests)
        self.assertEqual(("urban",), result.by_person)
        rows = self.rows()
        self.assertEqual(["completed"], [row["status"] for row in rows])
        # The other direction: with no stop, the fill sends its next
        # request and accepts the proposal.
        question, _seen = answering(None)
        result, runner, _keys = self.run_fill(
            [[ESCAPE, read()], [geo.call("urban", geo.urban_recode())],
             [read("Urban_Rural")]], question, variables=("urban",), batch="b2")
        self.assertEqual(2, runner.requests)
        self.assertIn("urban", result.accepted)

    def test_a_stop_before_any_request_is_no_audit_fault(self):
        # Every variable stopped before the first request: no request, and
        # the result names the stop.
        keys = StopKeys()

        class Early(StopBatchRunner):
            def run_turn(self, text, *, retry_text=None):
                self.keys.press_and_wait()
                return super().run_turn(text, retry_text=retry_text)

        runners: list = []

        def build(_provider, system, tools, dispatch, *, observer=None):
            runner = Early(system, tools, dispatch, observer, [[read()]])
            runner.keys = keys
            runners.append(runner)
            return runner

        question, _seen = answering("urban")
        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["urban"],
            find=geo.batch_find(), batch_id="b1", runner_factory=build,
            keys=keys, stop_question=question)
        self.assertEqual(0, runners[0].requests)
        self.assertEqual(("urban",), result.by_person)
        self.assertEqual([], self.rows())

    def test_each_request_keeps_its_row(self):
        question, _seen = answering("subnatid1")
        _result, runner, _keys = self.run_fill(
            [[ESCAPE, read()], [read("Urban_Rural")], self.three_good()], question)
        rows = self.rows()
        self.assertEqual(runner.requests, len(rows))
        self.assertEqual([1, 2, 3], [row["request_no"] for row in rows])
        self.assertEqual(["completed"] * 3, [row["status"] for row in rows])
        # The request in flight at the stop has its row with its call.
        self.assertEqual(["read_column_profiles"], rows[0]["tool_calls"])

    def test_with_no_key_source_the_turn_runs_in_this_thread(self):
        # The fill of before: no key source, no worker thread.
        seen = {}

        class Here(StopBatchRunner):
            def run_turn(self, text, *, retry_text=None):
                seen["main"] = threading.current_thread() is threading.main_thread()
                return super().run_turn(text, retry_text=retry_text)

        def build(_provider, system, tools, dispatch, *, observer=None):
            return Here(system, tools, dispatch, observer, [self.three_good()])

        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=list(geo.BATCH),
            find=geo.batch_find(), batch_id="b1", runner_factory=build)
        self.assertTrue(seen["main"])
        self.assertEqual(3, len(result.accepted))
        # With a key source, the turn runs in the worker thread.
        seen.clear()

        def build_keyed(_provider, system, tools, dispatch, *, observer=None):
            return Here(system, tools, dispatch, observer, [self.three_good()])

        section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=list(geo.BATCH),
            find=geo.batch_find(), batch_id="b2", runner_factory=build_keyed,
            keys=StopKeys(), stop_question=answering()[0])
        self.assertFalse(seen["main"])


class TheCtrlCOfAFillTests(FillCase):
    """A Ctrl-C stops the whole fill, also with the key source."""

    def setUp(self):
        super().setUp()
        held = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGINT, held)
        self.release = threading.Event()
        self.addCleanup(self.release.set)

    def blocked_factory(self, holder, requests, keys, during):
        """A runner whose first request is in flight while ``during`` runs
        (a Ctrl-C, or an Escape whose question raises). It goes on after
        the test sets ``release``."""
        release = self.release

        class Blocked(StopBatchRunner):
            def run_turn(self, text, *, retry_text=None):
                self.texts.append(text)
                for step in self.script:
                    if self.should_stop():
                        self.record_stop = True
                        break
                    self.requests += 1
                    if self.requests == 1:
                        during(self)
                        release.wait(20)
                    outcomes = []
                    for name, arguments in step:
                        if self.should_stop():
                            outcomes.append("skipped")
                            continue
                        self.replies.append(json.loads(str(
                            self.dispatch(name, arguments))))
                        outcomes.append("dispatched")
                    self.observer({
                        "request_no": self.requests, "status": "completed",
                        "input_tokens": 100, "output_tokens": 20,
                        "tool_calls": [name for name, _ in step],
                        "outcomes": outcomes, "empty_reply": False,
                        "elapsed_seconds": 0.1})
                return "done"

        def build(_provider, system, tools, dispatch, *, observer=None):
            runner = Blocked(system, tools, dispatch, observer, requests)
            runner.keys = keys
            holder.append(runner)
            return runner
        return build

    def worker_ends(self):
        self.release.set()
        for thread in threading.enumerate():
            if thread.name == "section-fill-turn":
                thread.join(10)
                self.assertFalse(thread.is_alive())

    def test_a_ctrl_c_while_the_agent_works_stops_the_fill(self):
        keys = StopKeys()
        runners: list = []
        build = self.blocked_factory(
            runners, [self.three_good(), [read()]], keys,
            lambda _runner: os.kill(os.getpid(), signal.SIGINT))
        with self.assertRaises(KeyboardInterrupt):
            section_session.run_section_fill(
                self.root, self.build, section="GEO", variables=list(geo.BATCH),
                find=geo.batch_find(), batch_id="b1", runner_factory=build,
                keys=keys, stop_question=answering()[0])
        self.worker_ends()
        runner = runners[0]
        # The fence: the reply of the request in flight saved nothing, and
        # no request came after it.
        self.assertEqual(1, runner.requests)
        for variable in geo.BATCH:
            failure = self.failure(variable)
            self.assertEqual("interrupted", failure["status"])
            self.assertNotIn("stopped_by", failure)
            self.assertFalse((self.attempt(variable) / "proposal.json").exists())
        # The request in flight has one row, "interrupted"; its late record
        # was dropped.
        self.assertEqual(["interrupted"], [row["status"] for row in self.rows()])
        self.assertEqual((1, 1, False), (keys.starts, keys.stops, keys.active))

    def test_a_ctrl_c_at_the_question_stops_the_fill(self):
        keys = StopKeys()
        runners: list = []

        def question(_names, _stop):
            raise KeyboardInterrupt

        build = self.blocked_factory(runners, [self.three_good()], keys,
                                     lambda _runner: keys.press_and_wait(
                                         release=self.release))
        with self.assertRaises(KeyboardInterrupt):
            section_session.run_section_fill(
                self.root, self.build, section="GEO", variables=list(geo.BATCH),
                find=geo.batch_find(), batch_id="b1", runner_factory=build,
                keys=keys, stop_question=question)
        self.worker_ends()
        self.assertEqual(1, runners[0].requests)
        self.assertEqual({"interrupted"},
                         {self.failure(name)["status"] for name in geo.BATCH})
        self.assertFalse(keys.active)
        # The fence: the reply of the request in flight saved nothing, and
        # the request has one row, "interrupted".
        for variable in geo.BATCH:
            self.assertFalse((self.attempt(variable) / "proposal.json").exists())
        self.assertEqual(["interrupted"], [row["status"] for row in self.rows()])

    def test_a_stopped_variable_keeps_its_stop_after_a_ctrl_c(self):
        keys = StopKeys()
        runners: list = []
        question, _seen = answering("subnatid1")

        def during(_runner):
            keys.press_and_wait()
            os.kill(os.getpid(), signal.SIGINT)

        build = self.blocked_factory(runners, [self.three_good()], keys, during)
        with self.assertRaises(KeyboardInterrupt):
            section_session.run_section_fill(
                self.root, self.build, section="GEO", variables=list(geo.BATCH),
                find=geo.batch_find(), batch_id="b1", runner_factory=build,
                keys=keys, stop_question=question)
        self.worker_ends()
        failure = self.failure("subnatid1")
        self.assertEqual(("failed", "person"),
                         (failure["status"], failure.get("stopped_by")))
        self.assertEqual(section_session.PERSON_STOP_REASON, failure["reason"])
        for variable in ("survey", "urban"):
            self.assertEqual("interrupted", self.failure(variable)["status"])


class EscapeGateway(gateway_fakes.CutOffGateway):
    """The scripted gateway of the real runner. Escape comes while request
    ``at`` is in flight, and its reply returns after the stop question."""

    def __init__(self, steps, keys, at=1):
        super().__init__(steps)
        self.keys = keys
        self.at = at
        self.responses = SimpleNamespace(create=self._escape_create)

    def _escape_create(self, *args, **kwargs):
        response = self._create(*args, **kwargs)
        if len(self.requests) == self.at:
            self.keys.press_and_wait()
        return response


class TheRealRunnerTests(FillCase):
    """The real readiness_chat runner on a scripted gateway."""

    def run_real(self, steps, question, variables, batch="b1"):
        keys = StopKeys()
        gateway = EscapeGateway(steps, keys)

        def build(_provider, system, tools, dispatch, *, observer=None):
            return gateway_fakes.runner_for(gateway, system, tools, dispatch,
                                            observer=observer)

        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=list(variables),
            find=geo.batch_find(), batch_id=batch, runner_factory=build,
            keys=keys, stop_question=question)
        return result, gateway

    def test_the_stop_of_the_last_variable_sends_no_next_request(self):
        steps = [("calls", [read()]), ("calls", [geo.call("urban", geo.urban_recode())]),
                 ("text", "done")]
        question, _seen = answering("urban")
        result, gateway = self.run_real(steps, question, ("urban",))
        # The gateway got the request in flight only.
        self.assertEqual(1, len(gateway.requests))
        self.assertEqual(("urban",), result.by_person)
        rows = self.rows()
        self.assertEqual(1, len(rows))
        # The transport skipped the call of the reply after the stop.
        self.assertEqual(["skipped"], rows[0]["outcomes"])
        # The other direction: with no stop, the next request goes, and the
        # proposal is accepted.
        question, _seen = answering(None)
        result, gateway = self.run_real(steps, question, ("urban",), batch="b2")
        self.assertEqual(2, len(gateway.requests))
        self.assertIn("urban", result.accepted)

    def test_the_model_reads_the_notice_and_the_others_go_on(self):
        steps = [("calls", [read()]),
                 ("calls", [geo.call("subnatid1", geo.subnatid1_recode())]),
                 ("calls", [geo.call("urban", geo.urban_recode())]),
                 ("text", "done")]
        question, _seen = answering("subnatid1")
        result, gateway = self.run_real(steps, question, geo.GEO)
        outputs = gateway_fakes.outputs_sent(gateway)
        # Request 2 sent the read output with the notice, and request 3 sent
        # the refusal of subnatid1. The acceptance of urban closed the last
        # open slot, so no request 4 went.
        self.assertEqual(notice("subnatid1"), json.loads(outputs[0])["notice"])
        self.assertEqual(REFUSAL, json.loads(outputs[1]))
        self.assertEqual(2, len(outputs))
        self.assertEqual(3, len(gateway.requests))
        self.assertEqual(["urban"], sorted(result.accepted))
        self.assertEqual(3, len(self.rows()))


class TheKeyWatchTests(unittest.TestCase):
    """escape_keys.watch with on_escape, on the simulated key source."""

    def test_escape_asks_and_the_work_goes_on(self):
        keys = StopKeys()
        seen = {}

        def on_escape():
            seen["main"] = threading.current_thread() is threading.main_thread()
            seen["active"] = keys.active

        def work():
            keys.press_and_wait()
            return "answered"

        self.assertEqual("answered", escape_keys.watch(work, keys,
                                                       on_escape=on_escape))
        self.assertEqual({"main": True, "active": False}, seen)
        self.assertEqual((2, 2, False), (keys.starts, keys.stops, keys.active))

    def test_without_on_escape_escape_still_cuts(self):
        keys = StopKeys()
        release = threading.Event()
        self.addCleanup(release.set)

        def work():
            keys.press_and_wait(release=release, seconds=5)
            return "late"

        with self.assertRaises(escape_keys.Escaped) as caught:
            escape_keys.watch(work, keys)
        release.set()
        caught.exception.worker.join(5)
        self.assertFalse(keys.active)

    def test_an_error_at_the_question_goes_up_and_stops_the_keys(self):
        keys = StopKeys()
        release = threading.Event()
        self.addCleanup(release.set)

        def on_escape():
            raise KeyboardInterrupt

        def work():
            keys.press_and_wait(release=release, seconds=5)

        with self.assertRaises(KeyboardInterrupt):
            escape_keys.watch(work, keys, on_escape=on_escape)
        release.set()
        self.assertFalse(keys.active)


class TheTerminalModeTests(key_tests.PtyCase):
    """watch with on_escape on a real pseudo-terminal: the question reads
    in the normal mode, and the cbreak mode comes back after it."""

    def test_the_question_has_the_normal_mode(self):
        seen = {}
        asked = threading.Event()

        def on_escape():
            seen["mode"] = termios.tcgetattr(self.slave)
            asked.set()

        def work():
            self.type(b"\x1b")
            if not asked.wait(10):
                raise AssertionError("no question")
            time.sleep(0.2)
            seen["after"] = termios.tcgetattr(self.slave)[3] & termios.ICANON
            return "done"

        self.assertEqual("done", escape_keys.watch(work, self.keys,
                                                   on_escape=on_escape))
        self.assertEqual(self.before, seen["mode"])
        # The watch started again after the question: cbreak mode.
        self.assertFalse(seen["after"])
        self.assert_mode_back()

    def test_an_arrow_key_asks_nothing(self):
        asked = []

        def work():
            self.type(b"\x1b[A")
            time.sleep(0.3)
            return "done"

        self.assertEqual("done", escape_keys.watch(
            work, self.keys, on_escape=lambda: asked.append(True)))
        self.assertEqual([], asked)
        self.assert_mode_back()


class TheStopQuestionTests(unittest.TestCase):
    """section_run.ask_stop on a screen with scripted answers."""

    def ask(self, names, *answers):
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        screen = plan_page.Screen(say=lines.append, ask=ask)
        return section_run.ask_stop(screen, names), lines

    def test_a_number_stops_that_variable(self):
        chosen, lines = self.ask(["age", "male", "urban"], "2")
        self.assertEqual("male", chosen)
        self.assertEqual(["Stop which variable? 1 age  2 male  3 urban "
                          "(Enter goes back): 2"], lines)

    def test_enter_an_escape_or_the_end_go_back(self):
        for answers in (("",), ("  ",), ("\x1b",), ()):
            with self.subTest(answers=answers):
                chosen, _lines = self.ask(["age", "male"], *answers)
                self.assertIsNone(chosen)

    def test_another_answer_asks_again(self):
        chosen, lines = self.ask(["age", "male"], "3", "x", "1")
        self.assertEqual("age", chosen)
        self.assertEqual(3, sum(line.startswith("Stop which variable?")
                                for line in lines))
        self.assertIn("FAIL  " + section_run.STOP_NUMBER.format(count=2), lines)

    def test_one_open_variable_needs_a_typed_yes(self):
        chosen, lines = self.ask(["urban"], "yes")
        self.assertEqual("urban", chosen)
        self.assertEqual(["Stop urban? Type yes to stop it (Enter goes back): "
                          "yes"], lines)
        self.assertEqual("urban", self.ask(["urban"], " YES ")[0])
        # CHANGED (2026-10-15, reply style): "y" stops it too, by the one
        # yes rule of ui.is_yes; it was in the list of the other direction.
        # "nope" and "yes no" are new there. Owner, 2026-10-15: "make sure
        # that yes, y, yeah, yup, etc. is recognized".
        self.assertEqual("urban", self.ask(["urban"], "y")[0])
        # The other direction: another answer stops nothing.
        for answer in ("", "1", "no", "nope", "yes no", "\x1b"):
            with self.subTest(answer=answer):
                self.assertIsNone(self.ask(["urban"], answer)[0])

    def test_a_digit_that_int_does_not_read_asks_again(self):
        # Added (2026-10-06, check round 1, item 1). "²" (a key of the
        # French AZERTY keyboard) and "①" pass str.isdigit(), but int()
        # refuses them. int() also refuses more than 4,300 digits. Before,
        # the ValueError stopped the run.
        for answer in ("²", "①", "1" * 5000):
            with self.subTest(answer=answer[:3]):
                chosen, lines = self.ask(["age", "male"], answer, "2")
                self.assertEqual("male", chosen)
                self.assertEqual(2, sum(line.startswith("Stop which variable?")
                                        for line in lines))
                self.assertIn("FAIL  " + section_run.STOP_NUMBER.format(count=2),
                              lines)
        # The other direction: a decimal digit that int() reads is a number.
        for answer in ("２", "٢"):
            with self.subTest(answer=answer):
                self.assertEqual("male", self.ask(["age", "male"], answer)[0])

    def test_a_ctrl_c_at_the_question_goes_up(self):
        screen = plan_page.Screen(say=[].append,
                                  ask=mock.Mock(side_effect=KeyboardInterrupt))
        with self.assertRaises(KeyboardInterrupt):
            section_run.ask_stop(screen, ["age", "male"])


class TheLiveLineTests(unittest.TestCase):
    def test_a_held_line_counts_and_draws_again_at_release(self):
        stream = io.StringIO()
        screen = plan_page.Screen(stream=stream, plain=True,
                                  clock=lambda: "12:00:00")
        live = run_common._LiveLine(screen, label="GEO")
        live.step("fill", "waiting")
        before = stream.getvalue()
        live.hold()
        live.tell(action="reading Region", tokens=120)
        # Nothing is drawn while the person answers; the reply counts.
        self.assertEqual(before, stream.getvalue())
        self.assertEqual((1, 120), (live.requests, live.tokens))
        live.release()
        self.assertIn("GEO, fill, reading Region", stream.getvalue()[len(before):])
        # The other direction: a line that is not held draws at once.
        live.tell(action="reading Urban_Rural")
        self.assertIn("reading Urban_Rural", stream.getvalue())


# ---------------------------------------------------------------------------
# the GEO run: the screen, the card and the rerun
# ---------------------------------------------------------------------------


class StopRunScript(run_tests.Script):
    """The GEO script whose fill request is in flight at an Escape.

    ``escape_at`` holds the numbers of the fills (1 is the first) whose
    request is in flight at an Escape. ``during(runner)`` runs while that
    request is in flight (by default, Escape and the wait for the
    question). The calls of the reply are the submissions of Script.fill."""

    def __init__(self):
        super().__init__()
        self.keys = StopKeys()
        self.release = threading.Event()
        self.during = lambda _runner: self.keys.press_and_wait(release=self.release)
        self.escape_at = {1}
        self.fills_seen = 0

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return StopRunRunner(self, dispatch, observer)


class StopRunRunner(run_tests.ScriptedRunner):
    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        if opening.get("message_type") != "section_fill_task":
            return super().run_turn(text, retry_text=retry_text)
        self.script.fills_seen += 1
        if self.script.fills_seen not in self.script.escape_at:
            return super().run_turn(text, retry_text=retry_text)
        self.record["openings"].append(opening)
        self.record["opening"] = opening
        self.record["kind"] = opening["message_type"]
        if self.should_stop():
            return "done"
        self.record["requests"] += 1
        self.script.during(self)
        calls = self.script.fill(opening)
        outcomes = []
        for name, arguments in calls:
            if self.should_stop():
                outcomes.append("skipped")
                continue
            self.record["replies"].append(json.loads(str(self.dispatch(name, arguments))))
            outcomes.append("dispatched")
        self.observer({"request_no": self.record["requests"], "status": "completed",
                       "input_tokens": 1000, "output_tokens": 200,
                       "tool_calls": [name for name, _ in calls],
                       "outcomes": outcomes, "empty_reply": False,
                       "elapsed_seconds": 0.1})
        return "done"


class StopRunCase(talk_tests.GeoTalkCase):
    def setUp(self):
        super().setUp()
        # No fill key source unless a test gives one, also when the tests
        # run on a terminal.
        patcher = mock.patch.object(section_run, "KEYS", lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_stop(self, script, *answers, fill_keys=True):
        """The GEO front door with the fill keys of ``script`` (or none)."""
        keys = script.keys if fill_keys else None
        with mock.patch.object(section_run, "KEYS", lambda: keys), \
                mock.patch.object(card_conversation, "KEYS", lambda: None):
            code, lines = self.case.front_door(script, *answers)
        script.release.set()
        for thread in threading.enumerate():
            if thread.name == "section-fill-turn":
                thread.join(10)
        return code, lines, "\n".join(lines)

    def fill_rows(self):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return [row for row in rows if row["agent"] == "section-fill"]


CHOICE = "Stop which variable? 1 subnatid1  2 urban (Enter goes back): "


class TheGeoRunTests(StopRunCase):
    def test_escape_and_a_number_stop_one_variable(self):
        script = StopRunScript()
        code, lines, text = self.run_stop(script, "yes", "1", "k", "a")
        self.assertEqual(0, code, text)
        self.assertIn(section_run.STOP_HELP, lines)
        self.assertIn(CHOICE + "1", lines)
        self.assertIn("flag  subnatid1 stopped. The other variables go on.", lines)
        self.assertIn("ok    GEO proposals received: 1 of 2, 1 stopped by you",
                      lines)
        # The card of the stopped variable: the reason, the notes, the flag
        # and the keys [s] and [k] only.
        card = card_of(lines, "subnatid1")
        body = "\n".join(card)
        self.assertEqual("stopped by you during the fill", logic(card))
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("* needed  " + section_run._NEEDED["person_stopped"], body)
        self.assertIn("* limit   " + section_run.PERSON_STOP_ISSUE, body)
        self.assertIn("flag  " + review.UNRESOLVED_FLAG, card)
        self.assertIn(CARD_KEYS, card)
        self.assertNotIn("[a]", body)
        self.assertNotIn("[c]", body)
        self.assertIn("flag  subnatid1 skipped for now", lines)
        self.assertIn("ok    urban approved", lines)
        self.assertIn("GEO: 1 approved, 0 skipped, 1 unresolved, 0 open", text)
        # The request in flight kept its row, and the run sent no other fill
        # request. The refused call of subnatid1 names no variable in the
        # row (decision B4b-D18).
        rows = self.fill_rows()
        self.assertEqual(["completed"], [row["status"] for row in rows])
        self.assertEqual(["urban"], rows[0]["variables"])

    def test_a_digit_that_int_does_not_read_asks_again(self):
        # Added (2026-10-06, check round 1, item 1). Before, "²" stopped the
        # run with a ValueError, and each variable got a failed receipt.
        script = StopRunScript()
        code, lines, text = self.run_stop(script, "yes", "²", "1", "k", "a")
        self.assertEqual(0, code, text)
        self.assertIn(CHOICE + "²", lines)
        self.assertIn("FAIL  " + section_run.STOP_NUMBER.format(count=2), lines)
        self.assertIn(CHOICE + "1", lines)
        self.assertIn("flag  subnatid1 stopped. The other variables go on.", lines)
        self.assertIn("ok    urban approved", lines)
        self.assertNotIn("ValueError", text)

    def test_the_lines_come_in_order(self):
        # The help line, the question, the stop line, the fill line, then
        # the stopped card.
        script = StopRunScript()
        code, lines, text = self.run_stop(script, "yes", "1", "k", "a")
        self.assertEqual(0, code, text)
        order = [lines.index(section_run.STOP_HELP), lines.index(CHOICE + "1"),
                 lines.index("flag  subnatid1 stopped. The other variables "
                             "go on."),
                 lines.index("ok    GEO proposals received: 1 of 2, 1 stopped "
                             "by you"),
                 lines.index(title_of("subnatid1"))]
        self.assertEqual(sorted(order), order)

    def test_enter_goes_back_and_stops_nothing(self):
        script = StopRunScript()
        code, lines, text = self.run_stop(script, "yes", "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(CHOICE, lines)
        self.assertIn(section_run.STOP_NONE, lines)
        self.assertIn("ok    GEO proposals received: 2 of 2", lines)
        self.assertNotIn("stopped by you", text)
        self.assertIn("ok    subnatid1 approved", lines)
        self.assertIn("ok    urban approved", lines)

    def test_one_open_variable_needs_a_typed_yes(self):
        script = StopRunScript()
        script.no_source = {"urban"}
        code, lines, text = self.run_stop(script, "yes", "yes", "k", "k")
        self.assertEqual(0, code, text)
        self.assertIn("Stop subnatid1? Type yes to stop it (Enter goes back): yes",
                      lines)
        self.assertIn("flag  subnatid1 stopped. No variable is left, so the "
                      "fill stops.", lines)
        self.assertEqual("stopped by you during the fill",
                         logic(card_of(lines, "subnatid1")))
        self.assertIn("ok    GEO proposals received: 0 of 1, 1 stopped by you",
                      lines)

    def test_one_open_variable_and_no_yes_stops_nothing(self):
        # The other direction: "no" stops nothing, and the proposal comes.
        script = StopRunScript()
        script.no_source = {"urban"}
        code, lines, text = self.run_stop(script, "yes", "no", "a", "k")
        self.assertEqual(0, code, text)
        self.assertIn("Stop subnatid1? Type yes to stop it (Enter goes back): no",
                      lines)
        self.assertIn(section_run.STOP_NONE, lines)
        self.assertIn("ok    subnatid1 approved", lines)

    def test_s_on_the_card_opens_the_talk(self):
        # CHANGED (2026-11-14, [s] on every card): [s] on the stopped card
        # opens the talk, and the typed text is its first message. The test
        # asserted the note prompt, one small fill with the note and no talk
        # question.
        script = StopRunScript()
        code, lines, text = self.run_stop(script, "yes", "1", "s", NOTE, "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn("What should the agent change? " + NOTE, lines)
        self.assertIn(card_conversation.TALK_QUESTION + NOTE, lines)
        self.assertIn("ok    " + card_conversation.REVISED, lines)
        # The talk is no fill: the fill of the run stays the only fill.
        self.assertEqual(1, len(self.fills(script)))
        self.assertIn("ok    subnatid1 approved", lines)

    def test_a_talk_with_no_change_shows_the_stopped_card_again(self):
        # CHANGED (2026-11-14, [s] on every card): the test was
        # test_escape_in_the_small_fill_of_s_needs_a_typed_yes. [s] on the
        # stopped card ran one small fill with the note, and an Escape in
        # that fill asked for a typed yes. [s] opens the talk now, so no
        # such fill runs. test_escape_in_the_conversation_still_cuts_one_message
        # covers an Escape in the talk. This test keeps the other parts: the
        # stopped card shows again after a talk with no change, [k] skips
        # it, and the fill keeps its one row.
        script = StopRunScript()
        script.talk_with = lambda opening, first: []
        code, lines, text = self.run_stop(script, "yes", "1", "s", NOTE, "", "k", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn(card_conversation.REVISED, text)
        # The keys of the stopped card come again, and [k] skips it. A talk
        # with no change prints no second card.
        self.assertEqual(1, lines.count(title_of("subnatid1")))
        self.assertEqual(2, sum(line.startswith("subnatid1 > ") for line in lines))
        self.assertEqual("stopped by you during the fill",
                         logic(card_of(lines, "subnatid1")))
        self.assertIn("flag  subnatid1 skipped for now", lines)
        self.assertEqual(1, len(self.fills(script)))
        self.assertEqual(["completed"], [row["status"] for row in self.fill_rows()])

    def fills(self, script):
        return [item for item in script.sessions
                if item.get("kind") == "section_fill_task"]

    def test_a_rerun_treats_the_stopped_card_as_skipped(self):
        script = StopRunScript()
        # The person stops subnatid1 and ends the input at its card.
        code, lines, text = self.run_stop(script, "yes", "1", None)
        self.assertEqual(2, code, text)
        payload = self.case.payload()
        card = self.case.current("subnatid1")
        self.assertTrue(review.stopped_by_person(card))
        self.assertEqual("skip", resume_scan.decided(self.case.survey, "subnatid1",
                                                     payload.revision))
        self.assertEqual("unresolved", review.outcome(card))
        # No decision file was written: the rerun reads the stop.
        self.assertFalse(any((card / name).exists()
                             for name in review.DECISION_RECORDS))
        # The rerun builds no model runner, shows no subnatid1 card, and
        # goes to urban.
        code, lines = self.case.run_section(None, "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn(title_of("subnatid1"), lines)
        self.assertIn(title_of("urban"), lines)
        self.assertIn("ok    urban approved", lines)
        self.assertIn("GEO: 1 approved, 0 skipped, 1 unresolved, 0 open", text)
        self.assertEqual(card, self.case.current("subnatid1"))

    def test_another_unresolved_card_still_shows_on_a_rerun(self):
        # The other direction of the rerun rule: a fill_stopped card with no
        # decision is not skipped.
        script = run_tests.Script()
        code, _lines = self.case.front_door(script, "yes", "a", None)
        self.assertEqual(2, code)
        attempt = section_run._unresolved_attempt(
            self.case.survey, self.case.payload(), "urban", section="GEO",
            origin="fill_stopped", reason="Invented reason.")
        self.assertFalse(review.stopped_by_person(attempt))
        self.assertIsNone(resume_scan.decided(self.case.survey, "urban",
                                              self.case.payload().revision))
        code, lines = self.case.run_section(None, "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(title_of("urban"), lines)
        self.assertIn("flag  urban skipped for now", lines)

    def test_a_rerun_after_a_ctrl_c_refills_only_the_open_variable(self):
        script = StopRunScript()

        def during(_runner):
            script.keys.press_and_wait(release=script.release)
            os.kill(os.getpid(), signal.SIGINT)
            script.release.wait(20)

        script.during = during
        code, lines, text = self.run_stop(script, "yes", "1")
        self.assertEqual(130, code, text)
        self.assertIn("flag  The GEO run was interrupted. Its completed work "
                      "was kept.", lines)
        self.assertEqual(["interrupted"],
                         [row["status"] for row in self.fill_rows()])
        # The rerun: subnatid1 kept its stop and counts as skipped; urban is
        # filled again, alone.
        rerun = StopRunScript()
        rerun.escape_at = set()
        code, lines = self.case.run_section(rerun, "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        fills = [item for item in rerun.sessions
                 if item.get("kind") == "section_fill_task"]
        self.assertEqual(1, len(fills))
        self.assertEqual(["urban"], [task["variable"] for task in
                                     fills[0]["opening"]["tasks"]["variables"]])
        self.assertTrue(review.stopped_by_person(self.case.current("subnatid1")))
        self.assertNotIn(title_of("subnatid1"), lines)
        self.assertIn("ok    urban approved", lines)
        self.assertNotIn(CHOICE, text)

    def test_ctrl_c_at_the_question_stops_the_run(self):
        script = StopRunScript()
        code, lines, text = self.run_stop(script, "yes", CTRL_C)
        self.assertEqual(130, code, text)
        self.assertIn(CHOICE, lines)
        self.assertIn("flag  The GEO run was interrupted. Its completed work "
                      "was kept.", lines)
        self.assertNotIn("stopped. The other variables go on", text)

    def test_escape_in_the_conversation_still_cuts_one_message(self):
        # The fill has its key source, and no Escape comes during the fill.
        # In the [s] conversation, Escape cuts one message as before, and no
        # stop question comes.
        script = talk_tests.CutScript()
        self.addCleanup(script.release.set)
        script.talk_with = lambda opening, first: []
        script.talk_reply = "The column Region gives the region."
        fill_keys = StopKeys()
        with mock.patch.object(section_run, "KEYS", lambda: fill_keys), \
                mock.patch.object(card_conversation, "KEYS", lambda: script.keys):
            code, lines = self.case.front_door(
                script, "yes", "s", f"{talk_tests.BLOCK} on this one.",
                talk_tests.release(script), talk_tests.QUESTION, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("flag  " + talk_tests.CUT, lines)
        self.assertNotIn("Stop which variable?", text)
        self.assertIn(section_run.STOP_HELP, lines)
        # The fill watched its keys once, and the conversation watched its
        # own.
        self.assertEqual((1, 1, False), (fill_keys.starts, fill_keys.stops,
                                         fill_keys.active))
        self.assertEqual(2, script.keys.starts)


class TheCardRuleTests(unittest.TestCase):
    def test_the_origin_texts(self):
        self.assertEqual(("stopped by you during the fill", False),
                         review.unresolved_logic({}, {"origin": "person_stopped"}))
        self.assertIn("person_stopped", section_run._NEEDED)
        # CHANGED (2026-11-14, [s] on every card): [s] on this card opens the
        # talk, so the origin is a talk origin. It asserted the other way.
        self.assertIn("person_stopped", section_run._TALK_FROM)
        self.assertNotIn("person_stopped", section_run._DERIVE_FROM)

    def test_the_section_page_names_the_key(self):
        self.assertEqual("Esc stops one variable while the fill runs.",
                         plan_page.FILL_ESCAPE)
        self.assertEqual("Esc stops one variable of this fill.",
                         section_run.STOP_HELP)


if __name__ == "__main__":
    unittest.main()
