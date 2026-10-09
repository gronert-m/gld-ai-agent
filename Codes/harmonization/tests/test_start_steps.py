"""The start steps of a session on the live line, and their seconds in the log.

Added (2026-10-08, s-start-speed). Owner report, 2026-10-08, on the GHA 2025
QLFS: in [s] the owner typed a question, pressed Enter, saw no response, and
"5 minutes later, it just showed EDU educat 7 talk wwaiting for the gateway,
request 1". The live line of [s] started only after the session was built
and signed in, so nothing showed from the Enter to request 1.

The rules:
1. From the Enter of an [s] message to request 1, and at the start of each
   find, fill and [s] session, the live line names each start step with its
   running seconds: "preparing the card (12 s)", "preparing the session",
   "signing in", "preparing the request", then the wait line of request 1.
2. A sign-in that passes SIGN_IN_HINT_SECONDS prints SIGN_IN_HINT once. A
   fast sign-in prints nothing.
3. The log row of request 1 of a session holds prep_seconds and
   sign_in_seconds, and no value. A later row holds neither.
4. Two [s] sessions within 60 minutes sign in once. After 60 minutes the
   next session signs in again.
5. The token reaches no file, no log row and no screen line.

The find and the fill run on the scripted runners of test_section_run.py.
The [s] sessions run on the real runner with a fake gateway client. The
clock is a fake. Every name, value and label is invented. No model call and
no network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import plan_page  # noqa: E402
import readiness_chat  # noqa: E402
import run_common  # noqa: E402
import section_session  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import wb_auth  # noqa: E402

QUESTION = "Which column gives the region, and how many codes does it have?"
REPLY = "The column Region gives the region. It has 3 codes."
TOKEN = "invented-bank-token-of-the-start-steps"
RULES = "This session is a conversation with the person"
STEPS = (card_conversation.PREPARING_CARD, section_session.PREPARING_SESSION,
         section_session.SIGNING_IN, section_session.PREPARING_REQUEST)
REAL_BUILD = readiness_chat.build_runner


class Clock:
    """A fake clock that moves only when a test moves it."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def say_screen():
    lines: list[str] = []
    return plan_page.Screen(say=lines.append), lines


class FakeLine(run_common._LiveLine):
    """A live line on a fake clock."""

    clock = Clock()

    def _now(self) -> float:
        return self.clock()


# ---------------------------------------------------------------------------
# 1. the live line
# ---------------------------------------------------------------------------


class TheStartStepLineTests(unittest.TestCase):
    def line(self):
        screen, lines = say_screen()
        live = FakeLine(screen, label="EDU educat7")
        live.clock = Clock()
        return live, lines

    def test_each_step_shows_its_running_seconds_in_order(self):
        live, _lines = self.line()
        clock = live.clock
        live.step("talk", "waiting for the model")
        seen = []
        for name, seconds in zip(STEPS, (12, 1, 3, 2)):
            live.tell(phase=name)
            clock.now += seconds
            seen.append(live._action_text())
        live.tell(waiting=1)
        clock.now += 40
        seen.append(live._action_text())
        self.assertEqual(["preparing the card (12 s)",
                          "preparing the session (1 s)",
                          "signing in (3 s)",
                          "preparing the request (2 s)",
                          "waiting for the gateway, request 1, 0:40"], seen)
        # The styled line shows the same words.
        self.assertIn("waiting for the gateway, request 1, 0:40", live.parts())

    def test_an_action_before_request_1_has_seconds_and_after_it_none(self):
        live, _lines = self.line()
        clock = live.clock
        live.step("talk", "waiting for the model")
        live.tell(phase=section_session.PREPARING_REQUEST)
        live.tell(action="reading an earlier GLD year")
        clock.now += 95
        self.assertEqual("reading an earlier GLD year (95 s)",
                         live._action_text())
        live.tell(waiting=1)
        live.tell(waiting=0)
        live.tell(tokens=10)
        # The other direction: after request 1 an action has no seconds.
        live.tell(action="reading column profiles")
        clock.now += 30
        self.assertEqual("reading column profiles", live._action_text())

    def test_a_step_with_the_name_of_the_current_one_keeps_its_seconds(self):
        live, _lines = self.line()
        clock = live.clock
        live.step("fill", "waiting for the model")
        live.tell(phase=section_session.PREPARING_SESSION)
        clock.now += 7
        live.tell(phase=section_session.PREPARING_SESSION)
        clock.now += 1
        self.assertEqual("preparing the session (8 s)", live._action_text())
        # The other direction: another name starts at 0.
        live.tell(phase=section_session.SIGNING_IN)
        self.assertEqual("signing in (0 s)", live._action_text())

    def test_a_reply_a_new_step_and_a_close_end_the_start_steps(self):
        for end in ("tokens", "step", "close", "empty"):
            with self.subTest(end=end):
                live, _lines = self.line()
                live.step("find", "waiting for the model")
                live.tell(phase=section_session.SIGNING_IN)
                if end == "tokens":
                    live.tell(tokens=10)
                    self.assertEqual("waiting for the model",
                                     live._action_text())
                elif end == "step":
                    live.step("checking", "reading the assembled dataset")
                    self.assertEqual("reading the assembled dataset",
                                     live._action_text())
                elif end == "close":
                    live.close()
                    self.assertIsNone(live.phase)
                else:
                    live.tell(phase="")
                    self.assertEqual("waiting for the model",
                                     live._action_text())

    def test_the_plain_line_prints_each_step_once_with_no_seconds(self):
        import io  # noqa: PLC0415

        stream = io.StringIO()
        screen = plan_page.Screen(stream=stream, plain=True,
                                  clock=lambda: "12:00:00")
        live = FakeLine(screen, label="EDU educat7")
        live.clock = Clock()
        with mock.patch.object(run_common.time, "monotonic", lambda: 50.0):
            live.step("talk", "waiting for the model")
            for name in STEPS:
                live.tell(phase=name)
                live.tell(phase=name)
                live.clock.now += 5
            live.tell(waiting=1)
        self.assertEqual([
            "12:00:00 EDU educat7, talk, waiting for the model, 0:00",
            "12:00:00 EDU educat7, talk, preparing the card, 0:00",
            "12:00:00 EDU educat7, talk, preparing the session, 0:00",
            "12:00:00 EDU educat7, talk, signing in, 0:00",
            "12:00:00 EDU educat7, talk, preparing the request, 0:00",
            "12:00:00 EDU educat7, talk, waiting for the gateway, request 1, 0:00",
        ], stream.getvalue().splitlines())

    def test_a_notice_prints_one_plain_line_and_a_held_line_prints_none(self):
        live, lines = self.line()
        live.step("talk", "waiting for the model")
        live.tell(notice=section_session.SIGN_IN_HINT)
        self.assertEqual([section_session.SIGN_IN_HINT], lines)
        live.hold()
        live.tell(notice=section_session.SIGN_IN_HINT)
        self.assertEqual([section_session.SIGN_IN_HINT], lines)


# ---------------------------------------------------------------------------
# 2. the hint of a slow sign-in
# ---------------------------------------------------------------------------


def _hint_threads():
    return [thread for thread in threading.enumerate()
            if thread.name == "sign-in-hint"]


class TheSignInHintTests(unittest.TestCase):
    class Runner:
        def __init__(self):
            self.started = None

        def set_prep_start(self, started):
            self.started = started
            return True

    def test_a_slow_sign_in_prints_the_hint_once(self):
        live, lines = TheStartStepLineTests.line(self)
        live.step("talk", "waiting for the model")
        told = []
        hinted = threading.Event()

        def tell(**fields):
            told.append(fields)
            live.tell(**fields)
            if "notice" in fields:
                hinted.set()

        runner = self.Runner()

        def slow_build(*_args, **_kwargs):
            # The sign-in waits until the watcher says it is slow.
            self.assertTrue(hinted.wait(5))
            return runner

        with mock.patch.object(section_session, "SIGN_IN_HINT_SECONDS", 0):
            built = section_session.build_signed_in(slow_build, tell, 77.0)
        self.assertIs(runner, built)
        self.assertEqual(77.0, runner.started)
        self.assertEqual([{"phase": section_session.SIGNING_IN},
                          {"notice": section_session.SIGN_IN_HINT},
                          {"phase": section_session.PREPARING_REQUEST}], told)
        self.assertEqual(1, lines.count(section_session.SIGN_IN_HINT))

    def test_a_fast_sign_in_prints_nothing(self):
        live, lines = TheStartStepLineTests.line(self)
        live.step("talk", "waiting for the model")
        told = []

        def tell(**fields):
            told.append(fields)
            live.tell(**fields)

        section_session.build_signed_in(lambda *_a, **_k: self.Runner(),
                                        tell, 1.0)
        for thread in _hint_threads():
            thread.join(5)
        self.assertEqual([{"phase": section_session.SIGNING_IN},
                          {"phase": section_session.PREPARING_REQUEST}], told)
        self.assertNotIn(section_session.SIGN_IN_HINT, lines)
        self.assertEqual(20, section_session.SIGN_IN_HINT_SECONDS)

    def test_a_failed_sign_in_raises_and_prints_nothing(self):
        live, lines = TheStartStepLineTests.line(self)

        def broken(*_args, **_kwargs):
            raise wb_auth.CompanyAuthError("the invented sign-in failed")

        with self.assertRaises(wb_auth.CompanyAuthError):
            section_session.build_signed_in(broken, live.tell, 1.0)
        for thread in _hint_threads():
            thread.join(5)
        self.assertNotIn(section_session.SIGN_IN_HINT, lines)


# ---------------------------------------------------------------------------
# 3 to 5. the [s] conversation on the real runner
# ---------------------------------------------------------------------------


class Gateway:
    """A fake gateway client of the real runner: each request gets the
    reply REPLY with no call. ``during`` runs inside each request."""

    def __init__(self, during=None):
        self.sent = 0
        self.during = during
        # A real client holds its token; the fake one does too.
        self.api_key = TOKEN
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **_kwargs):
        self.sent += 1
        if self.during is not None:
            self.during()
        usage = SimpleNamespace(input_tokens=100, output_tokens=20,
                                input_tokens_details=SimpleNamespace(
                                    cached_tokens=0))
        return SimpleNamespace(id=f"resp_{self.sent}", status="completed",
                               incomplete_details=None, output=[],
                               output_text=REPLY, usage=usage)


class RecordedLine(FakeLine):
    """The live line of the run, on the shared fake clock. Each told field
    is kept with the text of the line after it. A start step of the
    conversation lasts the seconds of ``DURATIONS`` (the time moves when
    the next field comes)."""

    DURATIONS = {card_conversation.PREPARING_CARD: 12,
                 section_session.PREPARING_SESSION: 1,
                 section_session.PREPARING_REQUEST: 2}
    told: list = []
    on_notice = None
    current = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        RecordedLine.current = self

    def tell(self, **fields):
        if self.phase is not None and self.step_name == "talk":
            self.clock.now += self.DURATIONS.get(self.phase[0], 0)
            self.told.append(("before", self._action_text()))
        super().tell(**fields)
        self.told.append((fields, self._action_text()))
        if "notice" in fields and self.on_notice is not None:
            self.on_notice()


class TheConversationStartTests(unittest.TestCase):
    def setUp(self):
        wb_auth.forget_client()
        self.addCleanup(wb_auth.forget_client)
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work
        self.clock = Clock()
        RecordedLine.clock = self.clock
        RecordedLine.told = []
        RecordedLine.on_notice = None
        self.signed_in = 0
        self.sign_in_wait = None
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for patcher in (
                mock.patch.object(run_common, "_LiveLine", RecordedLine),
                mock.patch.object(readiness_chat, "start_clock", self.clock),
                mock.patch.object(wb_auth, "company_client", self.sign_in),
                mock.patch.object(wb_auth, "company_model",
                                  lambda: "invented-model"),
                mock.patch.dict(os.environ, {
                    "WB_TEAM_NAME": "gld-test",
                    "GLD_READINESS_CONFIG": str(self.home / "config.json"),
                    "MAIFACTORY_API": "responses",
                    "MAIFACTORY_STATE": "server"})):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("MAIFACTORY_BASE_URL", None)
        self.gateway = Gateway(during=self.in_request)
        self.during = []

    def sign_in(self):
        """The fake sign-in: 3 seconds on the fake clock."""
        self.signed_in += 1
        if self.sign_in_wait is not None:
            self.sign_in_wait()
        self.clock.now += 3
        return self.gateway

    def in_request(self):
        """A request takes 40 seconds; the line is read during it."""
        self.clock.now += 40
        self.during.append(RecordedLine.current._action_text())

    def factory(self, script):
        scripted = script.factory

        def build(provider, system, tools, dispatch, *, observer=None):
            if RULES in system:
                return REAL_BUILD(provider, system, tools, dispatch,
                                  observer=observer)
            return scripted(provider, system, tools, dispatch,
                            observer=observer)
        script.factory = build
        return script

    def run_geo(self, *answers):
        script = self.factory(run_tests.Script())
        code, lines = self.case.front_door(script, *answers)
        return code, lines

    def talk_rows(self):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return [row for row in rows if row["agent"] == "card-conversation"]

    def talk_steps(self):
        """The texts of the line in the talk step, before each change."""
        return [text for fields, text in RecordedLine.told
                if fields == "before"]

    def test_the_steps_show_in_order_with_their_seconds(self):
        code, lines = self.run_geo("yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, self.gateway.sent)
        self.assertEqual(["preparing the card (12 s)",
                          "preparing the session (1 s)",
                          "signing in (3 s)",
                          "preparing the request (2 s)"],
                         self.talk_steps())
        self.assertEqual(["waiting for the gateway, request 1, 0:40"],
                         self.during)
        # The other direction: a fast sign-in prints no hint line.
        self.assertNotIn(section_session.SIGN_IN_HINT, lines)

    def test_the_find_and_the_fill_show_their_start_steps(self):
        code, lines = self.run_geo("yes", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        phases = [fields["phase"] for fields, _text in RecordedLine.told
                  if isinstance(fields, dict) and fields.get("phase")]
        # Each session (the find, then the fill) tells its three steps.
        self.assertEqual([section_session.PREPARING_SESSION,
                          section_session.SIGNING_IN,
                          section_session.PREPARING_REQUEST] * 2, phases)

    def test_request_1_has_its_seconds_and_no_value(self):
        code, lines = self.run_geo("yes", "s", QUESTION, "Read it again.", "",
                                   "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        rows = self.talk_rows()
        self.assertEqual([1, 2], [row["request_no"] for row in rows])
        # 12 + 1 + 3 + 2 seconds from the Enter to the send of request 1.
        self.assertEqual(18.0, rows[0]["prep_seconds"])
        self.assertEqual(3.0, rows[0]["sign_in_seconds"])
        # The other direction: request 2 (the next message) holds neither.
        self.assertNotIn("prep_seconds", rows[1])
        self.assertNotIn("sign_in_seconds", rows[1])
        text = json.dumps(rows)
        for private in (QUESTION, REPLY, "Read it again.", TOKEN):
            self.assertNotIn(private, text)

    def test_two_sessions_within_60_minutes_sign_in_once(self):
        # CHANGED (2026-10-08, sign-in 1 hour): the name says 60 in place
        # of 30, and the request of the first session now ends 59 minutes
        # later on a fake clock of wb_auth. Before, the test used the real
        # clock, so the second session came seconds later. The owner asked
        # for 1 hour. The asserts do not change.
        def later():
            self.in_request()
            wb_clock.now += 59 * 60

        wb_clock = Clock()
        self.gateway.during = later
        with mock.patch.object(wb_auth, "_now", wb_clock):
            code, lines = self.run_geo("yes", "s", QUESTION, "", "a",
                                       "s", QUESTION, "", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(2, self.gateway.sent)
        self.assertEqual(1, self.signed_in)
        rows = [row for row in self.talk_rows() if row["request_no"] == 1]
        self.assertEqual([3.0, 0.0], [row["sign_in_seconds"] for row in rows])

    def test_a_session_after_60_minutes_signs_in_again(self):
        # CHANGED (2026-10-08, sign-in 1 hour): 61 minutes in place of 31,
        # and the name says 60 in place of 30. The owner asked for 1 hour.
        def later():
            self.clock.now += 40
            # The request of the first session ends 61 minutes later.
            wb_clock.now += 61 * 60

        wb_clock = Clock()
        self.gateway.during = later
        with mock.patch.object(wb_auth, "_now", wb_clock):
            code, lines = self.run_geo("yes", "s", QUESTION, "", "a",
                                       "s", QUESTION, "", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(2, self.signed_in)

    def test_a_slow_sign_in_prints_the_hint_once(self):
        hinted = threading.Event()
        RecordedLine.on_notice = hinted.set
        self.sign_in_wait = lambda: self.assertTrue(hinted.wait(5))
        # The scripted find and fill build at once, so their watchers end
        # before half a second. The [s] sign-in waits for its hint.
        with mock.patch.object(section_session, "SIGN_IN_HINT_SECONDS", 0.5):
            code, lines = self.run_geo("yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, lines.count(section_session.SIGN_IN_HINT))

    def test_the_token_reaches_no_file_no_row_and_no_line(self):
        code, lines = self.run_geo("yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, self.signed_in)
        written = [path for root in (self.case.survey, self.home)
                   for path in Path(root).rglob("*") if path.is_file()]
        self.assertTrue(written)
        for path in written:
            self.assertNotIn(TOKEN.encode(), path.read_bytes(), str(path))
        self.assertNotIn(TOKEN, "\n".join(lines))
        self.assertNotIn(TOKEN, json.dumps([text for _fields, text
                                            in RecordedLine.told]))


if __name__ == "__main__":
    unittest.main()
