"""One signed-in client for each process, and the start times of request 1.

Added (2026-10-08, s-start-speed). Owner report, 2026-10-08, on the GHA 2025
QLFS: in [s] the owner typed a question, pressed Enter, saw no response, and
"5 minutes later, it just showed EDU educat 7 talk wwaiting for the gateway,
request 1". Each session signed in again (build_runner called
wb_auth.company_client every time), and the request log did not say where
the time went.

The rules:
1. wb_auth.shared_client keeps one signed-in client for each process. A new
   session within 60 minutes gets it with no sign-in. After 60 minutes, or
   after a 401 (the refresh of the runner), the session signs in again. A
   refused gateway address is still refused, and the held client keeps the
   redirect rule of company_client.
2. The record of request 1 of a runner holds prep_seconds and
   sign_in_seconds (both transports). A later request holds neither. They
   are ages of steps: no text, no value and no token.
3. The token stays in memory: no record, no environment variable and no
   settings file holds it.

The clients and the clock are fakes. No model call and no network call
happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import readiness_chat as rc  # noqa: E402
import wb_auth  # noqa: E402
from test_gateway_only import a_signed_in_bank_machine  # noqa: E402

TOKEN = "invented-bank-token-of-the-start-speed"


class Clock:
    """A fake clock that moves only when a test moves it."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class Expired(Exception):
    """A stand-in of the gateway answer to an expired token."""

    status_code = 401


class GatewayError(Exception):
    """A stand-in of a gateway error with a status code."""

    def __init__(self, status: int = 500) -> None:
        super().__init__(f"Error code: {status}")
        self.status_code = status


def _usage():
    return SimpleNamespace(input_tokens=10, output_tokens=5,
                           input_tokens_details=SimpleNamespace(cached_tokens=0))


class FakeClient:
    """A Responses and chat client. ``steps`` is the reply of each request:
    "call" (one call of the tool look), "text", or an error to raise."""

    def __init__(self, steps, name="client"):
        self.steps = list(steps)
        self.name = name
        self.sent = 0
        self.responses = SimpleNamespace(create=self.create_response)
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create_completion))

    def _step(self):
        self.sent += 1
        step = self.steps.pop(0) if self.steps else "text"
        if isinstance(step, BaseException):
            raise step
        return step

    def create_response(self, **_kwargs):
        step = self._step()
        output = ([SimpleNamespace(type="function_call", call_id=f"c{self.sent}",
                                   name="look", arguments="{}",
                                   status="completed", id=f"fc{self.sent}")]
                  if step == "call" else [])
        return SimpleNamespace(id=f"r{self.sent}", status="completed",
                               incomplete_details=None, output=output,
                               output_text="" if output else "done",
                               usage=_usage())

    def create_completion(self, **_kwargs):
        step = self._step()
        calls = None
        if step == "call":
            call_id = f"c{self.sent}"
            calls = [SimpleNamespace(
                id=call_id, type="function",
                function=SimpleNamespace(name="look", arguments="{}"),
                model_dump=lambda: {"id": call_id, "type": "function",
                                    "function": {"name": "look",
                                                 "arguments": "{}"}})]
        message = SimpleNamespace(content=None if calls else "done",
                                  tool_calls=calls)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="stop")],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))


TOOLS = [{"name": "look", "description": "Look at one invented thing.",
          "input_schema": {"type": "object", "properties": {}}}]


class HeldClientCase(unittest.TestCase):
    def setUp(self):
        wb_auth.forget_client()
        self.addCleanup(wb_auth.forget_client)
        self.clock = Clock()
        patcher = mock.patch.object(wb_auth, "_now", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)


class TheHeldClientTests(HeldClientCase):
    """Rule 1 with the real company_client and a fake itsai."""

    def test_two_sessions_within_60_minutes_sign_in_once(self):
        with a_signed_in_bank_machine(TOKEN) as signed_in:
            first = wb_auth.shared_client()
            # CHANGED (2026-10-08, sign-in 1 hour): 59 minutes in place of
            # 29, and the name says 60 in place of 30. The owner asked for
            # 1 hour: "The sign-in should be re-used for 1 hour not jsut 30
            # minutes". The edge of the window is 60 minutes now.
            self.clock.now += 59 * 60
            second = wb_auth.shared_client()
        self.assertIs(first, second)
        self.assertEqual(1, len(signed_in))
        # The held client is the client of company_client, with its rules:
        # the checked address and no redirect.
        self.assertFalse(first._client.follow_redirects)
        self.assertEqual(wb_auth.DEFAULT_BASE_URL, str(first.base_url))

    def test_a_session_after_60_minutes_signs_in_again(self):
        with a_signed_in_bank_machine(TOKEN) as signed_in:
            first = wb_auth.shared_client()
            # CHANGED (2026-10-08, sign-in 1 hour): 60 minutes in place of
            # 30, and the name says 60 in place of 30. The owner asked for
            # 1 hour. A client of exactly 60 minutes is not given again.
            self.clock.now += 60 * 60
            second = wb_auth.shared_client()
        self.assertIsNot(first, second)
        self.assertEqual(2, len(signed_in))

    def test_two_runners_within_60_minutes_sign_in_once(self):
        # CHANGED (2026-10-08, sign-in 1 hour): the name says 60 in place
        # of 30, because the owner asked for 1 hour. The asserts do not
        # change: the clock does not move in this test.
        with a_signed_in_bank_machine(TOKEN) as signed_in:
            rc.build_runner("company", "rules", [], lambda *_a: "")
            rc.build_runner("company", "rules", [], lambda *_a: "")
            self.assertEqual(1, len(signed_in))
            # The other direction: a forgotten client signs in again.
            wb_auth.forget_client()
            rc.build_runner("company", "rules", [], lambda *_a: "")
        self.assertEqual(2, len(signed_in))

    def test_a_refused_address_is_refused_with_a_held_client(self):
        with a_signed_in_bank_machine(TOKEN) as signed_in:
            held = wb_auth.shared_client()
            with mock.patch.dict(os.environ, {
                    "MAIFACTORY_BASE_URL": "https://worldbank.org.example.com/"}):
                with self.assertRaises(wb_auth.GatewayAddressError):
                    wb_auth.shared_client()
            # The good address gives the held client again.
            self.assertIs(held, wb_auth.shared_client())
        self.assertEqual(1, len(signed_in))

    def test_a_missing_team_name_gives_no_held_client(self):
        with a_signed_in_bank_machine(TOKEN):
            wb_auth.shared_client()
            with mock.patch.dict(os.environ, {"WB_TEAM_NAME": ""}):
                with self.assertRaises(wb_auth.CompanyAuthError):
                    wb_auth.shared_client()

    def test_another_sign_in_method_signs_in_again(self):
        with a_signed_in_bank_machine(TOKEN) as signed_in:
            first = wb_auth.shared_client()
            with mock.patch.dict(os.environ, {"WB_AUTH_ENV": "QA_DESKTOP"}):
                second = wb_auth.shared_client()
        self.assertIsNot(first, second)
        self.assertEqual(["DEV_DESKTOP", "QA_DESKTOP"], signed_in)

    def test_a_replaced_company_client_gets_its_own_client(self):
        with mock.patch.dict(os.environ, {"WB_TEAM_NAME": "gld-test"}):
            os.environ.pop("MAIFACTORY_BASE_URL", None)
            with mock.patch.object(wb_auth, "company_client",
                                   return_value="client A"):
                self.assertEqual("client A", wb_auth.shared_client())
            with mock.patch.object(wb_auth, "company_client",
                                   return_value="client B"):
                self.assertEqual("client B", wb_auth.shared_client())


class TheRefreshTests(HeldClientCase):
    """Rule 1 after a 401: the refresh of the runner signs in again, unless
    another session already did."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"WB_TEAM_NAME": "gld-test",
                                           "MAIFACTORY_API": "responses"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MAIFACTORY_BASE_URL", None)
        model = mock.patch.object(wb_auth, "company_model",
                                  return_value="invented-model")
        model.start()
        self.addCleanup(model.stop)

    def test_a_401_signs_in_again_and_the_next_session_gets_the_new_client(self):
        old = FakeClient([Expired("token expired")], name="old")
        new = FakeClient(["text", "text"], name="new")
        maker = mock.Mock(side_effect=[old, new])
        with mock.patch.object(wb_auth, "company_client", maker):
            runner = rc.build_runner("company", "rules", [], lambda *_a: "")
            self.assertEqual("done", runner.run_turn("go"))
            self.assertEqual(1, runner.refreshed)
            self.assertEqual(2, maker.call_count)
            self.assertEqual((1, 1), (old.sent, new.sent))
            # The other direction: the next session gets the new client
            # with no sign-in.
            later = rc.build_runner("company", "rules", [], lambda *_a: "")
            self.assertEqual("done", later.run_turn("go"))
        self.assertEqual(2, maker.call_count)
        self.assertEqual(2, new.sent)

    def test_a_second_401_on_the_old_client_takes_the_new_client(self):
        old = FakeClient([Expired("token expired"), Expired("token expired")],
                         name="old")
        new = FakeClient(["text", "text"], name="new")
        maker = mock.Mock(side_effect=[old, new])
        with mock.patch.object(wb_auth, "company_client", maker):
            first = rc.build_runner("company", "rules", [], lambda *_a: "")
            second = rc.build_runner("company", "rules", [], lambda *_a: "")
            self.assertEqual(1, maker.call_count)
            first.run_turn("go")
            second.run_turn("go")
        # The second session got its 401 on the old client too. Its refresh
        # took the client of the first refresh: one sign-in after the 401.
        self.assertEqual(2, maker.call_count)
        self.assertEqual((2, 2), (old.sent, new.sent))

    def test_a_401_after_60_minutes_signs_in_again(self):
        old = FakeClient([Expired("token expired")], name="old")
        new = FakeClient(["text"], name="new")
        maker = mock.Mock(side_effect=[old, new])
        with mock.patch.object(wb_auth, "company_client", maker):
            runner = rc.build_runner("company", "rules", [], lambda *_a: "")
            # CHANGED (2026-10-08, sign-in 1 hour): 61 minutes in place of
            # 31, and the name says 60 in place of 30. The owner asked for
            # 1 hour, so the 401 still comes after the end of the window.
            self.clock.now += 61 * 60
            self.assertEqual("done", runner.run_turn("go"))
        self.assertEqual(2, maker.call_count)


class TheStartTimesTests(HeldClientCase):
    """Rule 2: prep_seconds and sign_in_seconds on the record of request 1."""

    def runner(self, transport, client, *, sign_in_seconds=25.0):
        start = Clock(5000.0)

        def sign_in():
            start.now += sign_in_seconds
            return client

        settings = {"MAIFACTORY_API": transport}
        with mock.patch.object(rc, "start_clock", start), \
                mock.patch.object(wb_auth, "company_client", sign_in), \
                mock.patch.object(wb_auth, "company_model",
                                  return_value="invented-model"), \
                mock.patch.object(rc.gld_settings, "get",
                                  side_effect=lambda name, default=None:
                                  settings.get(name, default)):
            records = []
            runner = rc.build_runner("company", "rules", TOOLS,
                                     lambda *_a: "looked",
                                     observer=records.append)
        return runner, records, start

    def test_request_1_holds_the_start_times_in_both_transports(self):
        for transport in ("responses", "chat"):
            with self.subTest(transport=transport):
                client = FakeClient(["call", "text"])
                runner, records, start = self.runner(transport, client)
                # The session started 10 seconds before the build, and
                # request 1 goes 5 seconds after the sign-in.
                self.assertTrue(runner.set_prep_start(4990.0))

                def wait(number):
                    if number == 1:
                        start.now += 5

                runner.set_wait_hook(wait)
                with mock.patch.object(rc, "start_clock", start):
                    self.assertEqual("done", runner.run_turn("go"))
                self.assertEqual([1, 2], [row["request_no"] for row in records])
                self.assertEqual(40.0, records[0]["prep_seconds"])
                self.assertEqual(25.0, records[0]["sign_in_seconds"])
                # The other direction: request 2 holds neither.
                self.assertNotIn("prep_seconds", records[1])
                self.assertNotIn("sign_in_seconds", records[1])

    def test_without_a_session_start_the_count_starts_at_the_build(self):
        client = FakeClient(["text"])
        runner, records, start = self.runner("responses", client,
                                             sign_in_seconds=3.0)
        start.now += 2
        with mock.patch.object(rc, "start_clock", start):
            runner.run_turn("go")
        self.assertEqual(5.0, records[0]["prep_seconds"])
        self.assertEqual(3.0, records[0]["sign_in_seconds"])

    def test_a_held_client_gives_a_sign_in_of_0_seconds(self):
        client = FakeClient(["text", "text"])
        start = Clock(5000.0)

        def sign_in():
            start.now += 25
            return client

        rows = []
        with mock.patch.dict(os.environ, {"WB_TEAM_NAME": "gld-test",
                                          "MAIFACTORY_API": "responses"}), \
                mock.patch.object(rc, "start_clock", start), \
                mock.patch.object(wb_auth, "company_client", sign_in), \
                mock.patch.object(wb_auth, "company_model",
                                  return_value="invented-model"):
            os.environ.pop("MAIFACTORY_BASE_URL", None)
            for _session in range(2):
                records = []
                runner = rc.build_runner("company", "rules", [], lambda *_a: "",
                                         observer=records.append)
                runner.run_turn("go")
                rows.append(records[0])
        # The first session signed in; the second got the held client.
        self.assertEqual([25.0, 0.0], [row["sign_in_seconds"] for row in rows])

    def test_a_failed_request_1_still_holds_the_start_times(self):
        client = FakeClient([GatewayError(500)])
        runner, records, _start = self.runner("responses", client)
        with self.assertRaises(GatewayError):
            runner.run_turn("go")
        self.assertEqual("error", records[0]["status"])
        self.assertEqual(25.0, records[0]["sign_in_seconds"])
        self.assertIn("prep_seconds", records[0])

    def test_the_record_holds_names_and_numbers_only(self):
        client = FakeClient(["call", "text"])
        runner, records, _start = self.runner("responses", client)
        runner.run_turn("an invented question about PRIVATE_VALUE_93")
        known = {"request_no", "status", "incomplete_reason", "input_tokens",
                 "output_tokens", "reasoning_tokens", "cached_tokens",
                 "tool_calls", "outcomes", "empty_reply", "elapsed_seconds",
                 "prep_seconds", "sign_in_seconds"}
        self.assertEqual(set(), set(records[0]) - known)
        for name in ("prep_seconds", "sign_in_seconds"):
            self.assertIsInstance(records[0][name], float)
        text = json.dumps(records)
        self.assertNotIn("PRIVATE_VALUE_93", text)
        self.assertNotIn("looked", text)

    def test_a_custom_runner_ignores_the_session_start(self):
        runner = rc.ChatRunner("company", "m", [], lambda text: "done")
        self.assertFalse(runner.set_prep_start(1.0))


class TheTokenStaysInMemoryTests(HeldClientCase):
    """Rule 3."""

    def test_no_record_no_variable_and_no_settings_file_holds_the_token(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {
                    "GLD_USAGE_LEDGER": str(Path(tmp) / "ledger.json")}):
            with a_signed_in_bank_machine(TOKEN):
                client = wb_auth.shared_client()
                self.assertEqual(TOKEN, client.api_key)
                config = Path(os.environ["GLD_READINESS_CONFIG"])
                self.assertFalse(any(TOKEN in value
                                     for value in os.environ.values()))
                self.assertFalse(config.exists())
            written = [path for path in Path(tmp).rglob("*") if path.is_file()]
            self.assertFalse(any(TOKEN in path.read_text(errors="ignore")
                                 for path in written))
        # The record of request 1 holds no token.
        fake = FakeClient(["text"])
        records = []
        with mock.patch.object(wb_auth, "company_client", return_value=fake), \
                mock.patch.object(wb_auth, "company_model",
                                  return_value="invented-model"):
            runner = rc.build_runner("company", "rules", [], lambda *_a: "",
                                     observer=records.append)
        runner.run_turn("go")
        self.assertNotIn(TOKEN, json.dumps(records))


if __name__ == "__main__":
    unittest.main()
