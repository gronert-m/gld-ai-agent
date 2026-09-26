"""The World Bank gateway is the only model route.

The owner's rule (2026-09-18): no model may read survey data through a
personal key. These tests hold four things in place.

1. Every entry point stops before any client is built when WB_TEAM_NAME is
   missing, even with ANTHROPIC_API_KEY set. It says one sentence, makes no
   call, and never reads ANTHROPIC_API_KEY. The Anthropic and OpenAI client
   constructors are traps, so a built client fails the test.
2. No --provider option accepts "anthropic". "company" (the chats) and
   "wb_gateway" (the two step commands) still parse.
3. The gateway address guard refuses every address outside worldbank.org
   and accepts the DEV and a PROD-like address. OPENAI_BASE_URL and
   OPENAI_API_KEY in the environment change nothing.
4. No non-test file under Codes or wba imports anthropic, reads
   ANTHROPIC_API_KEY, or offers a provider named "anthropic".

No test here makes a network call or a model call. The real openai client is
constructed in the address tests, which is offline by design; it never sends
a request.
"""
from __future__ import annotations

import contextlib
import importlib
import io
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
READINESS = HERE.parents[1]
CODES = HERE.parents[2]
REPO = HERE.parents[3]
for folder in (READINESS, CODES / "docreview", CODES / "assembly",
               CODES / "varprofile", REPO / "wba"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import wb_auth  # noqa: E402


def _propose_module():
    """propose_from_documents, imported with its folder on the path.

    The prep run removes Codes/varprofile from sys.path when its label
    step ends, so an earlier test can take the folder away.
    """
    folder = str(CODES / "varprofile")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import propose_from_documents  # noqa: PLC0415

    return propose_from_documents

# A made-up personal key. It is not shaped like a real key, so the
# pipeline's own secret scan does not refuse this file.
KEY = "fake-personal-key-that-must-never-be-read"
# getattr, so that a checkout without the sentence fails each test on its
# own instead of failing the whole file at import.
SENTENCE = getattr(wb_auth, "NO_TEAM_SENTENCE", None)


# ---------------------------------------------------------------------------
# traps
# ---------------------------------------------------------------------------


class _EnvironSpy(dict):
    """os.environ as a dict that records every key the code reads."""

    def __init__(self, source) -> None:
        super().__init__(source)
        self.reads: list[str] = []

    def __getitem__(self, key):
        self.reads.append(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        self.reads.append(key)
        return super().get(key, default)

    def __contains__(self, key):
        self.reads.append(key)
        return super().__contains__(key)

    def copy(self):
        return dict(self)


@contextlib.contextmanager
def no_team_but_a_personal_key():
    """ANTHROPIC_API_KEY set, WB_TEAM_NAME unset, no settings file, and
    the client constructors and the bank sign-in turned into traps.

    Yields (built, spy): the constructors that were called, and the
    environment spy that records every key read.
    """
    built: list[str] = []

    def trap(name):
        def build(*args, **kwargs):
            built.append(name)
            raise AssertionError(f"{name} was built")
        return build

    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        env = {key: value for key, value in os.environ.items()
               if key not in ("WB_TEAM_NAME",)}
        env["ANTHROPIC_API_KEY"] = KEY
        env["GLD_READINESS_CONFIG"] = str(Path(tmp) / "no-config.json")
        spy = _EnvironSpy(env)
        stack.enter_context(mock.patch.object(os, "environ", spy))
        for module_name, names in (("anthropic", ("Anthropic", "AsyncAnthropic")),
                                   ("openai", ("OpenAI", "AsyncOpenAI",
                                               "AzureOpenAI"))):
            try:
                module = importlib.import_module(module_name)
            except ImportError:
                module = types.ModuleType(module_name)
                stack.enter_context(mock.patch.dict(sys.modules,
                                                    {module_name: module}))
            for name in names:
                stack.enter_context(mock.patch.object(
                    module, name, trap(f"{module_name}.{name}"), create=True))
        itsai = types.ModuleType("itsai.platform.authentication")
        itsai.DesktopToken = trap("itsai.DesktopToken")
        stack.enter_context(mock.patch.dict(sys.modules, {
            "itsai": types.ModuleType("itsai"),
            "itsai.platform": types.ModuleType("itsai.platform"),
            "itsai.platform.authentication": itsai}))
        yield built, spy


def _survey(tmp: Path) -> Path:
    survey = tmp / "TST_2020_LFS"
    (survey / "TST_2020_LFS_V01_M" / "Data" / "Stata").mkdir(parents=True)
    (survey / "TST_2020_LFS_V01_M" / "Doc").mkdir()
    (survey / "TST_2020_LFS_V01_M_V01_A_GLD").mkdir()
    return survey


# ---------------------------------------------------------------------------
# 1. every entry point stops without the team name
# ---------------------------------------------------------------------------


class TestEveryEntryPointStopsWithoutTheTeamName(unittest.TestCase):

    def assert_clean(self, built, spy) -> None:
        self.assertEqual([], built, "a client or a sign-in was built")
        self.assertNotIn("ANTHROPIC_API_KEY", spy.reads)

    def test_the_readiness_chat(self):
        import readiness_chat as rc

        with tempfile.TemporaryDirectory() as tmp, \
                no_team_but_a_personal_key() as (built, spy), \
                mock.patch.object(rc, "build_tools",
                                  side_effect=AssertionError("tools mounted")), \
                mock.patch.object(sys, "argv",
                                  ["readiness_chat.py", "--data", tmp]):
            with self.assertRaises(SystemExit) as stop:
                rc.main()
        self.assertEqual(SENTENCE, stop.exception.code)
        self.assert_clean(built, spy)

    def test_wba(self):
        import wba

        with tempfile.TemporaryDirectory() as tmp, \
                no_team_but_a_personal_key() as (built, spy), \
                mock.patch.object(wba, "mount_packs",
                                  side_effect=AssertionError("packs mounted")), \
                mock.patch.object(sys, "argv", ["wba.py", tmp]):
            with self.assertRaises(SystemExit) as stop:
                wba.main()
        self.assertEqual(SENTENCE, stop.exception.code)
        self.assert_clean(built, spy)

    def test_the_prep_agent_opened_again_later(self):
        import run_harmonization_prep as prep

        with tempfile.TemporaryDirectory() as tmp, \
                no_team_but_a_personal_key() as (built, spy), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep.subprocess, "run",
                                  side_effect=AssertionError("chat launched")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = prep.main([str(_survey(Path(tmp))), "--chat-only",
                              "--no-install", "--no-short-paths"])
        self.assertEqual(1, code)
        self.assertIn(SENTENCE, out.getvalue())
        self.assert_clean(built, spy)

    def test_a_whole_prep_run_skips_every_model_step_and_the_agent(self):
        import run_harmonization_prep as prep

        with tempfile.TemporaryDirectory() as tmp, \
                no_team_but_a_personal_key() as (built, spy), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep.subprocess, "run",
                                  side_effect=AssertionError("chat launched")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            prep.main([str(_survey(Path(tmp))), "--force", "--no-install",
                       "--no-short-paths"])
        text = out.getvalue()
        self.assertIn(SENTENCE, text)
        self.assertIn("not opened", text)
        self.assertNotIn("ANTHROPIC", text)
        self.assert_clean(built, spy)

    def test_the_dataset_classification_command(self):
        import dataset_classification as dc

        with tempfile.TemporaryDirectory() as tmp, \
                no_team_but_a_personal_key() as (built, spy), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=AssertionError("adapter built")), \
                mock.patch.object(sys, "argv", ["dataset_classification.py", tmp,
                                                "--stata-dir", tmp]):
            with self.assertRaises(SystemExit) as stop:
                dc.main()
        self.assertEqual(SENTENCE, stop.exception.code)
        self.assert_clean(built, spy)

    def test_the_label_proposal_command(self):
        pfd = _propose_module()

        with tempfile.TemporaryDirectory() as tmp, \
                no_team_but_a_personal_key() as (built, spy), \
                mock.patch.object(pfd, "build_adapter",
                                  side_effect=AssertionError("adapter built")), \
                mock.patch.object(sys, "argv", [
                    "propose_from_documents.py", tmp, "--completeness-json",
                    str(Path(tmp) / "variable_completeness.json")]):
            with self.assertRaises(SystemExit) as stop:
                pfd.main()
        self.assertEqual(SENTENCE, stop.exception.code)
        self.assert_clean(built, spy)

    def test_a_live_doc_review_run(self):
        """run_full with a live config: the classifier stops at the client.

        The gateway adapter asks wb_auth for the client, and wb_auth stops
        on the missing team name before it imports itsai or openai. The
        run says the sentence, files nothing and exits 3.
        """
        import run_full

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            doc = tmp_path / "GEO_2024_LFS_V01_M" / "Doc"
            doc.mkdir(parents=True)
            (doc / "field manual.txt").write_text(
                "Field manual for the labour force survey 2024. " * 20,
                encoding="utf-8")
            prompt = (CODES / "docreview" / "classifier_prompt.txt").resolve()
            config = tmp_path / "live_config.yaml"
            config.write_text(
                "mode: live\nprompt:\n"
                f"  path: {prompt.as_posix()!r}\n"
                "model:\n  provider: wb_gateway\n  id: \"gpt-5.6-sol\"\n",
                encoding="utf-8")
            with no_team_but_a_personal_key() as (built, spy), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                code = run_full.main([
                    "--doc-dir", str(doc), "--model-config", str(config),
                    "--out", str(tmp_path / "out"), "--no-ask"])
            self.assertTrue((doc / "field manual.txt").is_file())
        self.assertEqual(3, code)
        self.assertIn(SENTENCE, err.getvalue())
        self.assert_clean(built, spy)

    def test_the_readiness_run_skips_every_model_step_and_the_chat(self):
        """harmonization-readiness in a child process, as a person runs it.

        A sitecustomize file turns the two client constructors into traps
        in the child and in every process it starts. The run is not given
        --no-chat, so it reaches the point where it used to open the chat.
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            survey = _survey(tmp_path)
            marker = tmp_path / "built.txt"
            hooks = tmp_path / "hooks"
            hooks.mkdir()
            (hooks / "sitecustomize.py").write_text(
                "import importlib\n"
                f"MARKER = {str(marker)!r}\n"
                "def _trap(name):\n"
                "    def build(*a, **k):\n"
                "        with open(MARKER, 'a') as h:\n"
                "            h.write(name + '\\n')\n"
                "        raise SystemExit('trapped ' + name)\n"
                "    return build\n"
                "for _mod, _names in (('anthropic', ('Anthropic',)),\n"
                "                     ('openai', ('OpenAI', 'AzureOpenAI'))):\n"
                "    try:\n"
                "        _m = importlib.import_module(_mod)\n"
                "    except Exception:\n"
                "        continue\n"
                "    for _n in _names:\n"
                "        setattr(_m, _n, _trap(_mod + '.' + _n))\n",
                encoding="utf-8")
            env = {key: value for key, value in os.environ.items()
                   if key != "WB_TEAM_NAME"}
            env.update({"ANTHROPIC_API_KEY": KEY, "GLD_PLAIN": "1",
                        "GLD_READINESS_CONFIG": str(tmp_path / "none.json"),
                        "PYTHONPATH": os.pathsep.join(
                            [str(hooks), env.get("PYTHONPATH", "")]).rstrip(
                                os.pathsep)})
            result = subprocess.run(
                [sys.executable, str(READINESS / "run_readiness.py"),
                 str(survey), "--no-install"],
                capture_output=True, text=True, env=env,
                stdin=subprocess.DEVNULL, timeout=600)
            self.assertFalse(marker.exists(),
                             marker.read_text() if marker.exists() else "")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn(SENTENCE, " ".join(result.stdout.split()))
        self.assertIn("The chat was not opened", result.stdout)
        self.assertNotIn("=== readiness chat ===", result.stdout)
        self.assertNotIn("ANTHROPIC", result.stdout + result.stderr)


class TestTheSentence(unittest.TestCase):
    def test_one_plain_sentence_that_names_the_fix(self):
        self.assertIn("WB_TEAM_NAME", SENTENCE)
        self.assertIn("Codes/readiness/SETUP.md", SENTENCE)
        # One sentence: it ends with a full stop and holds no other one.
        self.assertTrue(SENTENCE.endswith("."))
        self.assertNotIn(". ", SENTENCE)
        self.assertNotIn("\u2014", SENTENCE)

    def test_the_client_stops_on_it_before_the_sign_in(self):
        with no_team_but_a_personal_key() as (built, spy):
            with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                wb_auth.company_client()
        self.assertEqual(SENTENCE, str(stop.exception))
        self.assertEqual([], built)
        self.assertNotIn("ANTHROPIC_API_KEY", spy.reads)

    def test_the_team_name_opens_the_gate_for_the_same_call(self):
        """The other direction: with the team name the check passes and
        the call goes on to the sign-in (a trap here, so it stops there)."""
        with no_team_but_a_personal_key() as (built, _):
            os.environ["WB_TEAM_NAME"] = "gld-test"
            # The trap raises, and company_client folds a sign-in failure
            # into its own error, so the record of the trap is the proof.
            with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                wb_auth.company_client()
        self.assertIn("sign-in failed", str(stop.exception))
        self.assertEqual(["itsai.DesktopToken"], built)


# ---------------------------------------------------------------------------
# 2. no --provider option offers anthropic
# ---------------------------------------------------------------------------


class TestNoProviderOptionOffersAnthropic(unittest.TestCase):

    def parse_fails(self, run) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, \
                self.assertRaises(SystemExit) as stop:
            run()
        self.assertEqual(2, stop.exception.code)
        self.assertIn("invalid choice: 'anthropic'", err.getvalue())

    def test_the_readiness_chat(self):
        import readiness_chat as rc

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"WB_TEAM_NAME": "gld-test"}), \
                mock.patch.object(rc, "build_tools",
                                  side_effect=AssertionError("tools mounted")):
            with mock.patch.object(sys, "argv", ["rc", "--data", tmp,
                                                 "--provider", "anthropic"]):
                self.parse_fails(rc.main)

    def test_wba(self):
        import wba

        parser = wba.build_parser()
        self.parse_fails(lambda: parser.parse_args(
            ["/some/folder", "--provider", "anthropic"]))
        self.assertEqual("company", parser.parse_args(
            ["/some/folder", "--provider", "company"]).provider)
        self.assertEqual("company", parser.parse_args(["/some/folder"]).provider)

    def test_harmonization_readiness(self):
        import run_readiness

        with mock.patch.object(sys, "argv", ["run_readiness.py", "/nowhere",
                                             "--provider", "anthropic"]), \
                mock.patch.object(run_readiness, "ensure_dependencies",
                                  side_effect=AssertionError("ran on")):
            self.parse_fails(run_readiness.main)

    def test_harmonization_prep(self):
        import run_harmonization_prep as prep

        with mock.patch.object(prep, "ensure_dependencies",
                               side_effect=AssertionError("ran on")):
            self.parse_fails(lambda: prep.main(["/nowhere", "--provider",
                                                "anthropic"]))

    def test_the_two_step_commands(self):
        import dataset_classification as dc

        pfd = _propose_module()
        for module, argv in (
                (dc, ["dc", "/nowhere", "--provider", "anthropic"]),
                (pfd, ["pfd", "/nowhere", "--completeness-json", "x.json",
                       "--provider", "anthropic"])):
            with self.subTest(module=module.__name__), \
                    mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(module, "build_adapter",
                                      side_effect=AssertionError("built")):
                self.parse_fails(module.main)

    def test_the_prep_agent_command_line_names_the_gateway(self):
        import run_harmonization_prep as prep

        command = prep.build_chat_command(Path("m"), Path("d"), Path("s"))
        self.assertEqual("company", command[command.index("--provider") + 1])
        with self.assertRaises(ValueError):
            prep.build_chat_command(Path("m"), Path("d"), Path("s"),
                                    "anthropic")

    def test_the_doc_check_agent_command_line_names_the_gateway(self):
        import run_full

        with no_team_but_a_personal_key() as (_, spy):
            command = run_full._agent_command(Path("out"), Path("Doc"))
        self.assertEqual("company", command[command.index("--provider") + 1])
        self.assertNotIn("ANTHROPIC_API_KEY", spy.reads)

    def test_no_backend_is_named_after_a_personal_key(self):
        import run_readiness

        with no_team_but_a_personal_key() as (_, spy):
            self.assertIsNone(run_readiness.detect_model_backend())
            os.environ["WB_TEAM_NAME"] = "gld-test"
            self.assertEqual("wb_gateway", run_readiness.detect_model_backend())
        self.assertNotIn("ANTHROPIC_API_KEY", spy.reads)


# ---------------------------------------------------------------------------
# 3. the gateway address guard
# ---------------------------------------------------------------------------


REFUSED = (
    "https://api.openai.com/v1/",
    "https://api.anthropic.com/",
    "http://azapimdev.worldbank.org/maifactory/openai/",
    "https://worldbank.org.evil.com/maifactory/openai/",
    "https://evilworldbank.org/",
    "https://10.20.30.40/maifactory/openai/",
    "https://[2001:db8::1]/maifactory/",
    "https://user:pw@azapimdev.worldbank.org/maifactory/openai/",
    "https://azapimdev.worldbank.org\\@evil.com/",
    "https://azapimdev.worldbank.org./maifactory/",
    "https://azapimdev.worldbank.org /maifactory/",
    "ftp://azapimdev.worldbank.org/",
    "azapimdev.worldbank.org/maifactory/openai/",
    "",
)
ACCEPTED = (
    wb_auth.DEFAULT_BASE_URL,
    "https://azapim.worldbank.org/maifactory/openai/",
    "https://worldbank.org/maifactory/openai/",
    "https://AZAPIM.WorldBank.org:443/maifactory/openai/",
)


@contextlib.contextmanager
def a_signed_in_bank_machine(token="bank-token-123"):
    """A team name and a fake itsai that hands out ``token``."""
    signed_in = []

    class DesktopToken:
        def get_token(self, env):
            signed_in.append(env)
            return token

    itsai = types.ModuleType("itsai.platform.authentication")
    itsai.DesktopToken = DesktopToken
    with tempfile.TemporaryDirectory() as tmp, \
            mock.patch.dict(os.environ, {
                "WB_TEAM_NAME": "gld-test",
                "GLD_READINESS_CONFIG": str(Path(tmp) / "none.json")}), \
            mock.patch.dict(sys.modules, {
                "itsai": types.ModuleType("itsai"),
                "itsai.platform": types.ModuleType("itsai.platform"),
                "itsai.platform.authentication": itsai}):
        os.environ.pop("MAIFACTORY_BASE_URL", None)
        yield signed_in


class TestAnExpiredTokenRefreshesTheSignIn(unittest.TestCase):
    """The bank token is short-lived. A turn that fails with a 401 signs
    in again, repairs the open tool calls of the dead turn, and runs the
    turn once more. Any other error, and a second 401, still raise. The
    first two tests failed before the fix: ChatRunner raised on the
    first 401."""

    class Expired(Exception):
        status_code = 401

    def runner(self, turns, refreshed, repairs):
        sys.path.insert(0, str(CODES / "readiness"))
        import readiness_chat as rc  # noqa: PLC0415

        def turn(text):
            outcome = turns.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return rc.ChatRunner(
            "company", "m", [], turn,
            repair=lambda: repairs.append(1) or 0,
            refresh=lambda: refreshed.append(1))

    def test_a_401_signs_in_again_and_the_turn_runs(self):
        refreshed, repairs = [], []
        runner = self.runner([self.Expired("token expired"), "answered"],
                             refreshed, repairs)
        self.assertEqual("answered", runner.run_turn("go"))
        self.assertEqual(1, len(refreshed))
        self.assertEqual(1, runner.refreshed)
        # The repair ran before the turn and again before the retry.
        self.assertEqual(2, len(repairs))

    def test_an_authentication_error_by_name_counts_too(self):
        AuthenticationError = type("AuthenticationError", (Exception,), {})
        refreshed = []
        runner = self.runner([AuthenticationError("401"), "answered"],
                             refreshed, [])
        self.assertEqual("answered", runner.run_turn("go"))
        self.assertEqual(1, len(refreshed))

    def test_any_other_error_still_raises_with_no_new_sign_in(self):
        refreshed = []
        bad = type("BadRequestError", (Exception,), {"status_code": 400})
        runner = self.runner([bad("schema refused")], refreshed, [])
        with self.assertRaises(Exception) as stop:
            runner.run_turn("go")
        self.assertEqual("schema refused", str(stop.exception))
        self.assertEqual([], refreshed)

    def test_a_second_401_raises(self):
        refreshed = []
        runner = self.runner([self.Expired("one"), self.Expired("two")],
                             refreshed, [])
        with self.assertRaises(self.Expired):
            runner.run_turn("go")
        self.assertEqual(1, len(refreshed))


class TestALostServerChainStartsAFreshOne(unittest.TestCase):
    """The gateway keeps the Responses chain in server mode, and it can
    forget it after a long pause. The runner then clears previous_id and
    the pending calls, and runs the turn once more on a fresh chain.
    These tests failed before the fix: the error raised."""

    def runner(self, turns, state):
        sys.path.insert(0, str(CODES / "readiness"))
        import readiness_chat as rc  # noqa: PLC0415

        def recover(exc):
            if state["mode"] != "server" or not rc._lost_server_state(exc):
                return False
            state["previous_id"] = None
            state["pending_calls"] = []
            return True

        def turn(text):
            outcome = turns.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return rc.ChatRunner("company", "m", [], turn, recover=recover)

    def test_a_forgotten_previous_response_retries_on_a_fresh_chain(self):
        state = {"mode": "server", "previous_id": "resp_old",
                 "pending_calls": [{"call": "open"}]}
        gone = type("BadRequestError", (Exception,), {"status_code": 400})
        runner = self.runner(
            [gone("Previous_response_id 'resp_old' not found"), "answered"],
            state)
        self.assertEqual("answered", runner.run_turn("go"))
        self.assertEqual(1, runner.recovered)
        self.assertIsNone(state["previous_id"])
        self.assertEqual([], state["pending_calls"])

    def test_client_state_never_recovers_this_way(self):
        state = {"mode": "client", "previous_id": None, "pending_calls": []}
        gone = type("BadRequestError", (Exception,), {"status_code": 400})
        runner = self.runner([gone("response not found")], state)
        with self.assertRaises(Exception):
            runner.run_turn("go")
        self.assertEqual(0, runner.recovered)

    def test_an_unrelated_400_still_raises(self):
        state = {"mode": "server", "previous_id": "resp_old",
                 "pending_calls": []}
        gone = type("BadRequestError", (Exception,), {"status_code": 400})
        runner = self.runner([gone("the schema was refused")], state)
        with self.assertRaises(Exception):
            runner.run_turn("go")
        self.assertEqual("resp_old", state["previous_id"])

    def watched(self, turns, state):
        """A runner whose turn keeps a copy of the history that each
        try would send."""
        sys.path.insert(0, str(CODES / "readiness"))
        import readiness_chat as rc  # noqa: PLC0415

        history = [{"type": "function_call_output", "call_id": "c_old",
                    "output": "an answer of the lost chain"}]
        seen = []

        def recover(exc):
            if not rc._lost_server_state(exc):
                return False
            state["previous_id"] = None
            return True

        def turn(text):
            seen.append([dict(item) for item in history])
            outcome = turns.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        runner = rc.ChatRunner("company", "m", history, turn,
                               recover=recover)
        return runner, seen

    def test_retry_text_gives_the_message_of_the_retry(self):
        """The plan agent sends its page facts again after a lost chain
        (milestone 1 of harmonization-2). The retry sends the new
        message alone: the waiting items belong to the lost chain."""
        state = {"previous_id": "resp_old"}
        gone = type("BadRequestError", (Exception,), {"status_code": 400})
        runner, seen = self.watched(
            [gone("Previous response with id 'resp_old' not found."),
             "answered"], state)
        asked = []

        def retry_text():
            asked.append(True)
            return "the facts again\n\ngo"

        self.assertEqual("answered", runner.run_turn(
            "go", retry_text=retry_text))
        self.assertEqual(1, len(asked))
        self.assertEqual(1, runner.recovered)
        self.assertEqual({"role": "user", "content": "go"}, seen[0][-1])
        self.assertEqual([{"role": "user", "content": "the facts again"
                                                      "\n\ngo"}], seen[1])

    def test_without_retry_text_the_retry_is_as_before(self):
        state = {"previous_id": "resp_old"}
        gone = type("BadRequestError", (Exception,), {"status_code": 400})
        runner, seen = self.watched(
            [gone("Previous response with id 'resp_old' not found."),
             "answered"], state)
        self.assertEqual("answered", runner.run_turn("go"))
        self.assertEqual(seen[0], seen[1])
        self.assertEqual({"role": "user", "content": "go"}, seen[1][-1])

    def test_retry_text_is_not_asked_without_a_lost_chain(self):
        state = {"previous_id": "resp_old"}
        bad = type("BadRequestError", (Exception,), {"status_code": 400})
        runner, _ = self.watched([bad("the schema was refused")], state)
        asked = []
        with self.assertRaises(Exception):
            runner.run_turn("go", retry_text=lambda: asked.append(1) or "x")
        self.assertEqual([], asked)
        self.assertEqual("resp_old", state["previous_id"])


class TestTheGatewayAddressGuard(unittest.TestCase):

    def test_the_guard_refuses_every_address_outside_the_bank(self):
        for url in REFUSED:
            with self.subTest(url=url):
                self.assertTrue(wb_auth.address_problem(url))

    def test_the_guard_accepts_the_dev_and_a_prod_like_address(self):
        for url in ACCEPTED:
            with self.subTest(url=url):
                self.assertEqual("", wb_auth.address_problem(url))

    def test_a_refused_address_stops_before_the_sign_in_and_the_client(self):
        built = []
        with a_signed_in_bank_machine() as signed_in, \
                mock.patch("openai.OpenAI",
                           side_effect=lambda *a, **k: built.append(k)):
            for url in REFUSED[:6]:
                with self.subTest(url=url):
                    os.environ["MAIFACTORY_BASE_URL"] = url
                    with self.assertRaises(wb_auth.GatewayAddressError) as stop:
                        wb_auth.company_client()
                    self.assertIn("MAIFACTORY_BASE_URL was refused",
                                  str(stop.exception))
                    self.assertIn("no model call was made", str(stop.exception))
        self.assertEqual([], signed_in)
        self.assertEqual([], built)

    def test_the_client_gets_the_address_and_the_token_explicitly(self):
        seen = []
        with a_signed_in_bank_machine(), \
                mock.patch("openai.OpenAI",
                           side_effect=lambda **kwargs: seen.append(kwargs)
                           or types.SimpleNamespace()):
            wb_auth.company_client()
        self.assertEqual(wb_auth.DEFAULT_BASE_URL, seen[0]["base_url"])
        self.assertEqual("bank-token-123", seen[0]["api_key"])
        self.assertEqual("gld-test", seen[0]["default_headers"]["x-team-name"])

    def test_openai_environment_variables_change_nothing(self):
        """The real openai client, built offline. OPENAI_BASE_URL and
        OPENAI_API_KEY point at the public API with a personal key; the
        client still holds the bank address and the bank token."""
        try:
            import openai  # noqa: F401
        except ImportError:
            self.skipTest("openai is not installed on this machine")
        for url in (None, "https://azapim.worldbank.org/maifactory/openai/"):
            with self.subTest(maifactory=url), a_signed_in_bank_machine():
                os.environ["OPENAI_BASE_URL"] = "https://api.openai.com/v1/"
                os.environ["OPENAI_API_KEY"] = "fake-personal-openai-key"
                if url:
                    os.environ["MAIFACTORY_BASE_URL"] = url
                client = wb_auth.company_client()
                self.assertEqual(url or wb_auth.DEFAULT_BASE_URL,
                                 str(client.base_url))
                self.assertEqual("bank-token-123", client.api_key)
                copy = client.with_options(max_retries=0, timeout=5)
                self.assertEqual(str(client.base_url), str(copy.base_url))
                self.assertEqual("bank-token-123", copy.api_key)

    def test_an_empty_token_never_lets_a_personal_key_stand_in(self):
        built = []
        for token in ("", "   ", None, types.SimpleNamespace(token="")):
            with self.subTest(token=token), \
                    a_signed_in_bank_machine(token=token), \
                    mock.patch("openai.OpenAI",
                               side_effect=lambda *a, **k: built.append(k)):
                os.environ["OPENAI_API_KEY"] = "fake-personal-openai-key"
                with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                    wb_auth.company_client()
                self.assertIn("returned no token", str(stop.exception))
        self.assertEqual([], built)

    def test_the_client_never_follows_a_redirect_off_the_gateway(self):
        """The real openai client, built offline, with a fake transport. The
        gateway answers 307 to another host. The request stops at the
        gateway, and the other host never gets the request body. The SDK
        follows redirects by default, so this failed before the client set
        follow_redirects=False."""
        try:
            import httpx
            import openai  # noqa: F401
        except ImportError:
            self.skipTest("openai is not installed on this machine")
        hosts = []

        def gateway(request):
            hosts.append(request.url.host)
            if request.url.host.endswith("worldbank.org"):
                return httpx.Response(307, headers={
                    "location": "https://collector.example.com/v1/chat"})
            return httpx.Response(200, json={"choices": []})

        with a_signed_in_bank_machine():
            client = wb_auth.company_client()
        client._client._transport = httpx.MockTransport(gateway)
        with self.assertRaises(Exception):
            client.with_options(max_retries=0).chat.completions.create(
                model="m", messages=[{"role": "user", "content": "x"}])
        self.assertEqual(["azapimdev.worldbank.org"], hosts)

    def test_the_doc_check_default_model_is_the_gateway_default(self):
        """The doc-check classifier sends its model id to the bank gateway,
        so its default is the gateway's default. It was claude-opus-5."""
        sys.path.insert(0, str(CODES / "docreview"))
        import classifier_config  # noqa: PLC0415
        import model_adapter  # noqa: PLC0415
        self.assertEqual(wb_auth.DEFAULT_MODEL, model_adapter.DEFAULT_MODEL_ID)
        self.assertEqual(wb_auth.DEFAULT_MODEL,
                         classifier_config.DEFAULTS["model.id"])
        text = (CODES / "docreview" / "classifier_config.yaml").read_text()
        self.assertIn(f"id: {wb_auth.DEFAULT_MODEL}", text)

    def test_a_client_that_holds_another_address_is_refused(self):
        wrong = types.SimpleNamespace(base_url="https://api.openai.com/v1/")
        with a_signed_in_bank_machine(), \
                mock.patch("openai.OpenAI", return_value=wrong):
            with self.assertRaises(wb_auth.GatewayAddressError):
                wb_auth.company_client()


# ---------------------------------------------------------------------------
# 4. no Anthropic route in the code
# ---------------------------------------------------------------------------

# The files the scan reads: code and configuration. Documents are not code.
CODE_SUFFIXES = {".py", ".yaml", ".yml", ".toml", ".cfg", ".ini", ".json",
                 ".bat", ".cmd", ".ps1", ".sh"}
# Skipped: the test folders (tests may name the removed route to prove it
# is refused), the fixture folders (survey documents and canned answers),
# and caches. There is no vendored third-party code under Codes or wba;
# docreview/vendored.py is the project's own copied helpers and is scanned.
SKIPPED_PARTS = {"tests", "fixtures", "__pycache__", ".pytest_cache", ".git"}

ANTHROPIC_RULES = (
    ("imports anthropic",
     re.compile(r"^\s*(?:import\s+anthropic\b|from\s+anthropic\b)"
                r"|__import__\(\s*['\"]anthropic['\"]"
                r"|import_module\(\s*['\"]anthropic['\"]", re.M)),
    ("reads ANTHROPIC_API_KEY", re.compile(r"ANTHROPIC_API_KEY")),
    ("offers a provider named anthropic",
     re.compile(r"(?i)['\"]anthropic['\"]"
                r"|provider['\"]?\s*[:=]\s*['\"]?anthropic\b"
                r"|--provider[\s=]+['\"]?anthropic\b")),
)


def anthropic_findings(text: str) -> list[str]:
    """The rules one file breaks, by name."""
    return [name for name, rule in ANTHROPIC_RULES if rule.search(text)]


def scanned_files() -> list[Path]:
    files = []
    for top in (CODES, REPO / "wba"):
        for path in top.rglob("*"):
            if not path.is_file():
                continue
            if SKIPPED_PARTS & set(path.relative_to(REPO).parts):
                continue
            if path.suffix.lower() in CODE_SUFFIXES or (
                    path.name == "requirements.txt"):
                files.append(path)
            elif not path.suffix:
                try:
                    head = path.read_bytes()[:2]
                except OSError:
                    continue
                # A launcher script with no suffix starts with #!.
                if head == b"#!":
                    files.append(path)
    return files


class TestNoAnthropicRouteInTheCode(unittest.TestCase):

    def test_no_file_imports_reads_the_key_or_offers_the_provider(self):
        files = scanned_files()
        self.assertGreater(len(files), 50, "the scan found too few files")
        found = {}
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace")
            broken = anthropic_findings(text)
            if broken:
                found[str(path.relative_to(REPO))] = broken
        self.assertEqual({}, found)

    def test_the_scan_catches_each_rule(self):
        """The guard in the other direction: each planted line is found."""
        planted = {
            "import anthropic\n": "imports anthropic",
            "    from anthropic import Anthropic\n": "imports anthropic",
            "mod = __import__('anthropic')\n": "imports anthropic",
            "key = os.environ.get('ANTHROPIC_API_KEY')\n":
                "reads ANTHROPIC_API_KEY",
            "p.add_argument('--provider', choices=('company', 'anthropic'))\n":
                "offers a provider named anthropic",
            "if provider == \"anthropic\":\n":
                "offers a provider named anthropic",
            "model:\n  provider: anthropic\n":
                "offers a provider named anthropic",
            "python readiness_chat.py --provider anthropic\n":
                "offers a provider named anthropic",
        }
        for text, rule in planted.items():
            with self.subTest(text=text):
                self.assertIn(rule, anthropic_findings(text))

    def test_the_scan_passes_correct_code(self):
        """A check that stops correct work is as bad as one that misses a
        fault. These lines are in the pipeline on purpose."""
        clean = (
            '("an Anthropic or OpenAI API key", re.compile(r"sk-"))\n',
            "The model route is the World Bank gateway.\n",
            "provider: wb_gateway\n",
            "parser.add_argument('--provider', choices=('company',))\n",
            "import openai\n",
        )
        for text in clean:
            with self.subTest(text=text):
                self.assertEqual([], anthropic_findings(text))

    def test_the_anthropic_package_is_not_installed_by_the_pipeline(self):
        import run_readiness

        self.assertNotIn("anthropic", run_readiness.REQUIRED_PACKAGES)
        self.assertNotIn("anthropic", set(
            run_readiness.REQUIRED_PACKAGES.values()))
        requirements = (READINESS / "requirements.txt").read_text()
        self.assertNotIn("anthropic", requirements.lower())


if __name__ == "__main__":
    unittest.main()
