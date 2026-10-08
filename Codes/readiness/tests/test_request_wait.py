"""The time limit of a gateway request and the wait hook of the runner.

Added (2026-10-03, hotfix). Owner, 2026-10-03: "so i spawned an agent and it
started to the find, and its been checking the find result for 10 minutes
now.. whsts goin gon". The openai default time limit is 600 seconds, so a
hung request held the screen for 10 minutes. The gateway client now has a
limit of 180 seconds, and the runner tells a wait hook when each request
starts and ends, so the live line can say "waiting for the gateway, request
N, m:ss". The B4a rules stay: a 5xx goes once more, and a timeout is not
sent again.

The clients are fakes or the real openai client built offline. No model
call and no network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import sys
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


class StatusError(Exception):
    """A fake gateway error with a status code."""

    def __init__(self, status: int) -> None:
        super().__init__(f"Error code: {status}")
        self.status_code = status


class APITimeoutError(Exception):
    """A stand-in with the class name of the openai timeout error."""


def reply(text: str = "done") -> SimpleNamespace:
    usage = SimpleNamespace(input_tokens=10, output_tokens=5,
                            input_tokens_details=SimpleNamespace(cached_tokens=0))
    return SimpleNamespace(id="r1", status="completed", incomplete_details=None,
                           output=[], output_text=text, usage=usage)


def completion(text: str = "done") -> SimpleNamespace:
    message = SimpleNamespace(content=text, tool_calls=None)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))


class TheRequestTimeLimitTests(unittest.TestCase):
    def test_the_client_waits_with_no_time_limit(self):
        # CHANGED (2026-10-08): this test was
        # test_the_client_gets_180_seconds and asserted 180. The owner asked
        # to stop the time limit ("please stop that"), so the client gets
        # None: it waits until the gateway answers.
        seen = []
        with a_signed_in_bank_machine(), \
                mock.patch("openai.OpenAI",
                           side_effect=lambda **kwargs: seen.append(kwargs)
                           or SimpleNamespace()):
            wb_auth.company_client()
        self.assertIsNone(wb_auth.REQUEST_TIMEOUT_SECONDS)
        self.assertIsNone(seen[0]["timeout"])
        # The other rules of the client stay.
        self.assertEqual(wb_auth.DEFAULT_BASE_URL, seen[0]["base_url"])
        self.assertEqual("bank-token-123", seen[0]["api_key"])

    def test_the_real_client_has_no_time_limit_for_each_request(self):
        # CHANGED (2026-10-08): it asserted client.timeout == 180.
        try:
            import openai  # noqa: F401
        except ImportError:
            self.skipTest("openai is not installed on this machine")
        with a_signed_in_bank_machine():
            client = wb_auth.company_client()
        self.assertIsNone(client.timeout)
        # The request control copies the client with no retry. The copy
        # keeps the client's time limit (none since 2026-10-08), and the
        # default of 600 seconds is gone. CHANGED (2026-10-08): it asserted
        # copy.timeout == 180.
        control = rc.RequestControl()
        copy = control.client_for_request(client)
        self.assertIsNone(copy.timeout)
        self.assertEqual(0, copy.max_retries)
        self.assertNotEqual(600, copy.timeout)

    def test_a_timeout_is_not_sent_again_and_a_500_is(self):
        # The B4a rules with the holder of a harmonization session.
        for error, sent in ((APITimeoutError("hung"), 1), (StatusError(500), 2)):
            with self.subTest(error=type(error).__name__):
                calls = []

                def create(**_kwargs):
                    calls.append(1)
                    if len(calls) == 1:
                        raise error
                    return reply()

                client = SimpleNamespace(responses=SimpleNamespace(create=create))
                control = rc.RequestControl()
                state = {"instructions": "x", "input": [], "previous_id": None,
                         "pending_calls": [], "mode": "server"}
                holder = {"server_retries": 1}
                if sent == 1:
                    with self.assertRaises(APITimeoutError) as raised:
                        rc.turn_responses(client, "m", state, [], lambda *a: "",
                                          control=control, retries=holder)
                    self.assertEqual("a timeout",
                                     rc.gateway_fault(raised.exception))
                else:
                    rc.turn_responses(client, "m", state, [], lambda *a: "",
                                      control=control, retries=holder)
                self.assertEqual(sent, len(calls))


class TheWaitHookTests(unittest.TestCase):
    def runner(self, create, transport="responses"):
        client = SimpleNamespace(
            responses=SimpleNamespace(create=create),
            chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with mock.patch.object(rc.wb_auth, "company_client", lambda: client), \
                mock.patch.object(rc.wb_auth, "company_model", lambda: "m"), \
                mock.patch.object(rc.gld_settings, "get",
                                  lambda name, default="": (
                                      transport if name == "MAIFACTORY_API"
                                      else default)):
            return rc.build_runner("company", "system", [], lambda *a: "")

    def test_the_hook_hears_the_start_and_the_end_of_each_request(self):
        for transport, answer in (("responses", reply), ("chat", completion)):
            with self.subTest(transport=transport):
                heard = []
                during = []

                def create(**_kwargs):
                    during.append(list(heard))
                    return answer()

                runner = self.runner(create, transport)
                self.assertTrue(runner.set_wait_hook(heard.append))
                runner.run_turn("first")
                runner.run_turn("second")
                # Request 1 starts, ends; request 2 starts, ends.
                self.assertEqual([1, 0, 2, 0], heard)
                # The hook heard the start before the gateway answered.
                self.assertEqual([[1], [1, 0, 2]], during)

    def test_a_failed_request_still_ends_the_wait(self):
        heard = []

        def create(**_kwargs):
            raise StatusError(400)

        runner = self.runner(create)
        runner.set_wait_hook(heard.append)
        with self.assertRaises(StatusError):
            runner.run_turn("go")
        self.assertEqual([1, 0], heard)

    def test_a_hook_that_fails_changes_nothing_and_no_hook_hears_nothing(self):
        def broken(_number):
            raise RuntimeError("display")

        runner = self.runner(lambda **_kwargs: reply("ok"))
        runner.set_wait_hook(broken)
        self.assertEqual("ok", runner.run_turn("go"))
        # The other direction: a runner with no hook, and a custom runner
        # with no request control, which refuses the hook.
        runner = self.runner(lambda **_kwargs: reply("ok"))
        self.assertEqual("ok", runner.run_turn("go"))
        custom = rc.ChatRunner("company", "m", [], lambda text: "ok")
        self.assertFalse(custom.set_wait_hook(print))


if __name__ == "__main__":
    unittest.main()
