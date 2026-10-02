"""The sign-in question of harmonization (App or Desktop).

The owner, 2026-10-01: "it should ask everytime we launch the
harmonization-readiness or prep or harmonization". His go-ahead: "Yes,
keep 5.6 sol, then build this overnight as well".

These tests hold the question in place in both directions:

1. A launch that can make a model call asks before the plan page, and its
   answer is in GLD_GATEWAY_SIGN_IN when the page starts.
2. --sign-in answers with no prompt. No person at the keyboard takes
   WB_AUTH_METHOD. An App answer with a missing value stops the launch
   before the page, with no model call.
3. The launches that cannot make a model call do not ask: --help,
   --plan-only, no team name, and a survey folder that does not exist.
4. --plan-only asks once before a planning agent opens, and not again.

No test makes a network call or a model call. The planning agent and the
run are fakes.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import plan_fixtures as fx  # noqa: E402

import gateway_sign_in  # noqa: E402  (Codes/readiness, through plan_page)
import wb_auth  # noqa: E402

SCOPE = "api://fake-gateway-scope/.default"
_TOUCHED = ("WB_TEAM_NAME", "MAI_TEAM_NAME", "WB_AUTH_METHOD",
            "WB_AUTH_SCOPE", "WB_CREDENTIALS_FILE", wb_auth.SIGN_IN_ENV,
            *wb_auth.APP_VARIABLES)


def trap(*_args, **_kwargs):
    raise AssertionError("the sign-in question was asked")


class _Machine(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        environment = mock.patch.dict(os.environ, {
            "GLD_READINESS_CONFIG": str(self.root / "config.json"),
            "GLD_USAGE_LEDGER": str(self.root / "ledger.json")})
        environment.start()
        self.addCleanup(environment.stop)
        for name in _TOUCHED:
            os.environ.pop(name, None)
        os.environ["WB_TEAM_NAME"] = "gld-test"
        self.survey = self.root / "GEO_2024_LFS"
        self.survey.mkdir()

    def config(self, **values) -> None:
        (self.root / "config.json").write_text(json.dumps(values),
                                               encoding="utf-8")

    def launch(self, *flags, keyboard=False, answers=()):
        """main() with the run as a fake that keeps the sign-in it saw."""
        seen: list = []

        def fake_run(*args, **kwargs):
            seen.append(os.environ.get(wb_auth.SIGN_IN_ENV))
            return 0

        replies = list(answers)
        out = io.StringIO()
        with mock.patch.object(harmonize, "run", side_effect=fake_run), \
                mock.patch.object(gateway_sign_in, "has_keyboard",
                                  return_value=keyboard), \
                mock.patch("builtins.input",
                           lambda prompt="": replies.pop(0)), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as stop:
                harmonize.main([str(self.survey), *flags])
        return stop.exception.code, seen, out.getvalue()


class TestTheLaunchAsks(_Machine):

    def test_the_question_comes_before_the_page(self):
        code, seen, out = self.launch(keyboard=True, answers=["d"])
        self.assertEqual(0, code)
        self.assertEqual(["desktop"], seen)
        self.assertLess(out.index(gateway_sign_in.WARNING),
                        out.index(gateway_sign_in.QUESTION))

    def test_the_section_run_asks_too(self):
        code, seen, _ = self.launch("--section", "GEO", keyboard=True,
                                    answers=["d"])
        self.assertEqual((0, ["desktop"]), (code, seen))

    def test_the_flag_answers_with_no_prompt(self):
        code, seen, out = self.launch("--sign-in", "desktop", keyboard=True)
        self.assertEqual((0, ["desktop"]), (code, seen))
        self.assertNotIn(gateway_sign_in.QUESTION, out)
        self.assertIn("Gateway sign-in: Desktop (--sign-in desktop).", out)

    def test_no_person_takes_the_setting(self):
        self.config(WB_AUTH_METHOD="desktop")
        code, seen, out = self.launch()
        self.assertEqual((0, ["desktop"]), (code, seen))
        self.assertIn("No person is at the keyboard, so the gateway sign-in "
                      "is Desktop, from WB_AUTH_METHOD in the settings.", out)

    def test_app_with_a_missing_value_stops_before_the_page(self):
        code, seen, out = self.launch("--sign-in", "app")
        self.assertEqual(1, code)
        self.assertEqual([], seen)
        self.assertIn("The App sign-in cannot start", out)
        self.assertIn("WB_AUTH_SCOPE is not set", out)
        self.assertNotIn(wb_auth.SIGN_IN_ENV, os.environ)

    def test_app_with_every_value_goes_on(self):
        """The other direction: App with the values and the package."""
        env_file = self.root / "app.env"
        env_file.write_text("AZURE_TENANT_ID=t\nAZURE_CLIENT_ID=c\n"
                            "AZURE_CLIENT_SECRET=s\n", encoding="utf-8")
        self.config(WB_AUTH_SCOPE=SCOPE, WB_CREDENTIALS_FILE=str(env_file))
        identity = types.ModuleType("azure.identity")
        with mock.patch.dict(sys.modules, {"azure.identity": identity}):
            code, seen, _ = self.launch(keyboard=True, answers=["a"])
        self.assertEqual((0, ["app"]), (code, seen))


class TestTheLaunchesWithNoModelCallDoNotAsk(_Machine):

    def quiet_launch(self, *argv):
        with mock.patch.object(gateway_sign_in, "settle", side_effect=trap), \
                mock.patch.object(harmonize, "run", return_value=0) as run, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit) as stop:
                harmonize.main(list(argv))
        return stop.exception.code, run, out.getvalue()

    def test_plan_only(self):
        code, run, _ = self.quiet_launch(str(self.survey), "--plan-only")
        self.assertEqual(0, code)
        run.assert_called_once()

    def test_no_team_name(self):
        os.environ.pop("WB_TEAM_NAME")
        code, run, _ = self.quiet_launch(str(self.survey))
        self.assertEqual(0, code)
        run.assert_called_once()

    def test_a_missing_survey_folder(self):
        code, run, _ = self.quiet_launch(str(self.root / "nowhere"))
        self.assertEqual(0, code)
        run.assert_called_once()

    def test_help(self):
        code, run, out = self.quiet_launch("--help")
        self.assertEqual(0, code)
        run.assert_not_called()
        self.assertIn("--sign-in {app,desktop}", out)


class TestThePlanningAgentOfPlanOnly(_Machine):
    """--plan-only asks nothing at the start. A text that opens the
    planning agent asks the question first, once."""

    def setUp(self) -> None:
        super().setUp()
        self.schema = fx.build_schema(self.root)
        self.survey = fx.build_survey(self.root, "prepped")
        self.agents: list = []

        def fake_agent(command):
            self.agents.append(os.environ.get(wb_auth.SIGN_IN_ENV))
            return 0

        runner = mock.patch.object(harmonize, "run_agent", fake_agent)
        runner.start()
        self.addCleanup(runner.stop)
        harmonize._SIGN_IN_FLAG = None

    def page(self, *answers, keyboard=True):
        held: list[str] = []
        queue = list(answers)

        def ask(shown: str):
            if not queue:
                raise EOFError
            answer = queue.pop(0)
            held.append(shown + answer)
            return answer

        with mock.patch.object(gateway_sign_in, "has_keyboard",
                               return_value=keyboard), fx.no_process():
            code = harmonize.run(self.survey, gld_schema=self.schema,
                                 ask=fx.limited(ask, len(answers) + 1),
                                 say=held.append, confirmation_only=True)
        return code, held

    def test_the_agent_asks_once_and_gets_the_answer(self):
        code, held = self.page("what is this?", "d", "and this?")
        self.assertEqual(0, code)
        self.assertEqual(["desktop", "desktop"], self.agents)
        text = "\n".join(held)
        self.assertEqual(1, text.count(gateway_sign_in.QUESTION))
        self.assertLess(text.index(gateway_sign_in.WARNING),
                        text.index(gateway_sign_in.QUESTION))

    def test_no_team_name_asks_nothing(self):
        os.environ.pop("WB_TEAM_NAME")
        code, held = self.page("what is this?")
        self.assertEqual(0, code)
        self.assertEqual([None], self.agents)
        self.assertNotIn(gateway_sign_in.QUESTION, "\n".join(held))

    def test_a_launch_that_asked_does_not_ask_again(self):
        os.environ[wb_auth.SIGN_IN_ENV] = "desktop"
        code, held = self.page("what is this?")
        self.assertEqual(["desktop"], self.agents)
        self.assertNotIn(gateway_sign_in.QUESTION, "\n".join(held))

    def test_an_app_stop_opens_no_agent(self):
        harmonize._SIGN_IN_FLAG = "app"
        self.addCleanup(setattr, harmonize, "_SIGN_IN_FLAG", None)
        code, held = self.page("what is this?")
        self.assertEqual(0, code)
        self.assertEqual([], self.agents)
        self.assertIn("The App sign-in cannot start", "\n".join(held))


if __name__ == "__main__":
    unittest.main()
