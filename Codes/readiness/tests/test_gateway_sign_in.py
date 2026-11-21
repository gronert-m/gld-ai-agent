"""The gateway sign-in: App (client credentials) or Desktop, asked at launch.

The owner, 2026-10-01: "it should ask everytime we launch the
harmonization-readiness or prep or harmonization... please select sign-in
method to the gateway App or Desktop? Warn that if app, it requires World
Bank network". His go-ahead: "Yes, keep 5.6 sol, then build this overnight
as well".

These tests hold five things, each in both directions:

1. company_client. Desktop is unchanged. App builds the client with the
   token of the credential and the checked address. A missing value is
   named, and no client is built.
2. The secret. A sentinel secret appears in no screen text, log, exception
   or saved file.
3. The question. It shows the warning and the two choices. --sign-in skips
   it. The end of input and a run with no keyboard take WB_AUTH_METHOD. A
   child process does not ask again.
4. The launches. harmonization-readiness and harmonization-prep ask before
   any model step, and the launches that cannot make a model call do not
   ask. (harmonization: Codes/harmonization/tests/test_harmonize_sign_in.py)
5. --configure asks the three settings and never asks or saves the secret.
6. The credentials file (the brief's Addition). With no WB_CREDENTIALS_FILE,
   App reads credentials.env next to config.json, and a missing file is
   named by its exact path. A file inside a git folder or a OneDrive folder
   gets one warning line, and the run goes on.

No test makes a network call or a model call. azure-identity and itsai are
fakes, and the openai client is built offline or is a fake.
"""
from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import traceback
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
READINESS = HERE.parents[1]
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import gateway_sign_in  # noqa: E402
import readiness_rule  # noqa: E402
import gld_settings  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import run_readiness  # noqa: E402
import ui  # noqa: E402
import wb_auth  # noqa: E402

# The sentinel secret. It has no digit, so the secret scan of the
# code-change tools does not take it for a real key.
SECRET = "sentinel-app-secret-that-must-never-show"
TENANT = "fake-tenant-id"
CLIENT = "fake-client-id"
SCOPE = "api://fake-gateway-scope/.default"
APP_TOKEN = "fake-app-token"
DESKTOP_TOKEN = "fake-desktop-token"

# Every variable this file sets or clears, so each test starts clean.
_TOUCHED = ("WB_TEAM_NAME", "MAI_TEAM_NAME", "WB_AUTH_METHOD",
            "WB_AUTH_SCOPE", "WB_CREDENTIALS_FILE", "MAIFACTORY_BASE_URL",
            "OPENAI_API_KEY", "OPENAI_BASE_URL", wb_auth.SIGN_IN_ENV,
            *wb_auth.APP_VARIABLES)


@contextlib.contextmanager
def a_machine(*, config: dict | None = None, env_file: str | None = None,
              environ: dict | None = None):
    """A temporary settings file, an optional .env file, and a clean
    environment with the team name. Yields the temporary folder."""
    with tempfile.TemporaryDirectory() as tmp, \
            mock.patch.dict(os.environ, {}, clear=False):
        root = Path(tmp)
        for name in _TOUCHED:
            os.environ.pop(name, None)
        os.environ["WB_TEAM_NAME"] = "gld-test"
        os.environ["GLD_READINESS_CONFIG"] = str(root / "config.json")
        blob = dict(config or {})
        if env_file is not None:
            (root / "app.env").write_text(env_file, encoding="utf-8")
            blob.setdefault("WB_CREDENTIALS_FILE", str(root / "app.env"))
        (root / "config.json").write_text(json.dumps(blob), encoding="utf-8")
        os.environ.update(environ or {})
        yield root


def the_env_file(secret: str = SECRET) -> str:
    return (f"# the bank's sample .env\n"
            f"AZURE_TENANT_ID={TENANT}\n"
            f"export AZURE_CLIENT_ID='{CLIENT}'\n"
            f'AZURE_CLIENT_SECRET="{secret}"\n'
            f"MAI_TEAM_NAME=gld-test\n")


@contextlib.contextmanager
def a_fake_azure(*, fail: Exception | None = None, token=APP_TOKEN):
    """azure.identity with a ClientSecretCredential that records its
    arguments and returns ``token``, or raises ``fail``."""
    built: list[dict] = []

    class ClientSecretCredential:
        def __init__(self, tenant_id, client_id, client_secret, **kwargs):
            self.record = {"tenant_id": tenant_id, "client_id": client_id,
                           "client_secret": client_secret, "closed": False}
            built.append(self.record)

        def get_token(self, *scopes, **kwargs):
            self.record["scopes"] = scopes
            if fail is not None:
                raise fail
            return types.SimpleNamespace(token=token, expires_on=0)

        def close(self):
            self.record["closed"] = True

    identity = types.ModuleType("azure.identity")
    identity.ClientSecretCredential = ClientSecretCredential
    azure = types.ModuleType("azure")
    azure.identity = identity
    with mock.patch.dict(sys.modules, {"azure": azure,
                                       "azure.identity": identity}):
        yield built


@contextlib.contextmanager
def a_fake_itsai(token=DESKTOP_TOKEN):
    signed_in: list[str] = []

    class DesktopToken:
        def get_token(self, env):
            signed_in.append(env)
            return token

    module = types.ModuleType("itsai.platform.authentication")
    module.DesktopToken = DesktopToken
    with mock.patch.dict(sys.modules, {
            "itsai": types.ModuleType("itsai"),
            "itsai.platform": types.ModuleType("itsai.platform"),
            "itsai.platform.authentication": module}):
        yield signed_in


@contextlib.contextmanager
def no_azure():
    """azure.identity cannot be imported."""
    with mock.patch.dict(sys.modules, {"azure": None, "azure.identity": None}):
        yield


@contextlib.contextmanager
def a_client_trap():
    """openai.OpenAI as a recorder: it keeps its arguments."""
    seen: list[dict] = []

    def build(**kwargs):
        seen.append(kwargs)
        return types.SimpleNamespace(base_url=kwargs["base_url"])

    with mock.patch("openai.OpenAI", side_effect=build):
        yield seen


def app_config(**extra) -> dict:
    return {"WB_AUTH_METHOD": "app", "WB_AUTH_SCOPE": SCOPE, **extra}


# ---------------------------------------------------------------------------
# 1. company_client: Desktop is unchanged, App builds the client
# ---------------------------------------------------------------------------


class TestDesktopIsUnchanged(unittest.TestCase):

    def test_no_setting_and_no_choice_signs_in_with_desktop(self):
        with a_machine(), a_fake_itsai() as signed_in, \
                a_fake_azure() as built, a_client_trap() as seen:
            wb_auth.company_client()
        self.assertEqual([wb_auth.DEFAULT_AUTH_ENV], signed_in)
        self.assertEqual([], built)
        self.assertEqual(DESKTOP_TOKEN, seen[0]["api_key"])
        self.assertEqual(wb_auth.DEFAULT_BASE_URL, seen[0]["base_url"])
        self.assertEqual({"x-source-type": "interactive",
                          "x-team-name": "gld-test"},
                         seen[0]["default_headers"])

    def test_the_launch_choice_wins_over_the_setting(self):
        """WB_AUTH_METHOD says app, the launch chose desktop: Desktop."""
        with a_machine(config=app_config(), env_file=the_env_file(),
                       environ={wb_auth.SIGN_IN_ENV: "desktop"}), \
                a_fake_itsai() as signed_in, a_fake_azure() as built, \
                a_client_trap() as seen:
            wb_auth.company_client()
        self.assertEqual(1, len(signed_in))
        self.assertEqual([], built)
        self.assertEqual(DESKTOP_TOKEN, seen[0]["api_key"])

    def test_an_unknown_method_stops_before_any_sign_in(self):
        for environ, config, named in (
                ({wb_auth.SIGN_IN_ENV: "maybe"}, {}, wb_auth.SIGN_IN_ENV),
                ({}, {"WB_AUTH_METHOD": "maybe"}, "WB_AUTH_METHOD")):
            with self.subTest(named=named), \
                    a_machine(config=config, environ=environ), \
                    a_fake_itsai() as signed_in, a_fake_azure() as built, \
                    a_client_trap() as seen:
                with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                    wb_auth.company_client()
                self.assertIn(named, str(stop.exception))
                self.assertNotIn("maybe", str(stop.exception))
                self.assertEqual(([], [], []), (signed_in, built, seen))


class TestAppBuildsTheClient(unittest.TestCase):

    def test_the_client_gets_the_app_token_and_the_checked_address(self):
        with a_machine(config=app_config(), env_file=the_env_file()), \
                a_fake_itsai() as signed_in, a_fake_azure() as built, \
                a_client_trap() as seen:
            wb_auth.company_client()
        self.assertEqual([], signed_in)
        self.assertEqual([{"tenant_id": TENANT, "client_id": CLIENT,
                           "client_secret": SECRET, "closed": True,
                           "scopes": (SCOPE,)}], built)
        self.assertEqual(APP_TOKEN, seen[0]["api_key"])
        self.assertEqual(wb_auth.DEFAULT_BASE_URL, seen[0]["base_url"])
        self.assertEqual({"x-source-type": "interactive",
                          "x-team-name": "gld-test"},
                         seen[0]["default_headers"])

    def test_the_real_client_holds_the_token_and_refuses_redirects(self):
        """The real openai client, built offline. OPENAI_API_KEY and
        OPENAI_BASE_URL change nothing on the App route either."""
        try:
            import openai  # noqa: F401
        except ImportError:
            self.skipTest("openai is not installed on this machine")
        with a_machine(config=app_config(), env_file=the_env_file(),
                       environ={"OPENAI_API_KEY": "fake-personal-key",
                                "OPENAI_BASE_URL": "https://api.openai.com/v1/"}), \
                a_fake_azure():
            client = wb_auth.company_client()
        self.assertEqual(wb_auth.DEFAULT_BASE_URL, str(client.base_url))
        self.assertEqual(APP_TOKEN, client.api_key)
        self.assertFalse(client._client.follow_redirects)
        self.assertNotIn(SECRET, repr(vars(client)))

    def test_a_refused_address_stops_the_app_route_before_the_sign_in(self):
        with a_machine(config=app_config(), env_file=the_env_file(),
                       environ={"MAIFACTORY_BASE_URL":
                                "https://worldbank.org.evil.com/x/"}), \
                a_fake_azure() as built, a_client_trap() as seen:
            with self.assertRaises(wb_auth.GatewayAddressError):
                wb_auth.company_client()
        self.assertEqual(([], []), (built, seen))

    def test_the_environment_comes_before_the_file(self):
        with a_machine(config=app_config(),
                       env_file=the_env_file(secret="file-secret-value"),
                       environ={"AZURE_TENANT_ID": "tenant-from-environment",
                                "AZURE_CLIENT_SECRET": SECRET}), \
                a_fake_azure() as built, a_client_trap():
            wb_auth.company_client()
        self.assertEqual("tenant-from-environment", built[0]["tenant_id"])
        self.assertEqual(CLIENT, built[0]["client_id"])
        self.assertEqual(SECRET, built[0]["client_secret"])

    def test_the_values_can_all_come_from_the_environment(self):
        with a_machine(config=app_config(), environ={
                "AZURE_TENANT_ID": TENANT, "AZURE_CLIENT_ID": CLIENT,
                "AZURE_CLIENT_SECRET": SECRET}), \
                a_fake_azure() as built, a_client_trap() as seen:
            wb_auth.company_client()
        self.assertEqual(SECRET, built[0]["client_secret"])
        self.assertEqual(APP_TOKEN, seen[0]["api_key"])

    def test_no_setting_reads_the_default_file_next_to_config_json(self):
        """The brief's Addition, item 1: with no WB_CREDENTIALS_FILE, App
        reads credentials.env next to config.json."""
        with a_machine(config=app_config()) as root, \
                a_fake_azure() as built, a_client_trap() as seen:
            (root / "credentials.env").write_text(the_env_file(),
                                                  encoding="utf-8")
            self.assertEqual(root / "credentials.env",
                             wb_auth.default_credentials_file())
            self.assertEqual([], wb_auth.app_problems())
            wb_auth.company_client()
        self.assertEqual(SECRET, built[0]["client_secret"])
        self.assertEqual(APP_TOKEN, seen[0]["api_key"])

    def test_the_default_place_is_the_gld_readiness_folder_of_home(self):
        with a_machine() as root, mock.patch.dict(os.environ,
                                                  {"HOME": str(root)}):
            os.environ.pop("GLD_READINESS_CONFIG")
            self.assertEqual(
                Path.home() / ".gld-readiness" / "credentials.env",
                wb_auth.default_credentials_file())
            self.assertEqual(root / ".gld-readiness" / "credentials.env",
                             wb_auth.credentials_file())

    def test_the_setting_wins_over_the_default_file(self):
        with a_machine(config=app_config(), env_file=the_env_file()) as root, \
                a_fake_azure() as built, a_client_trap():
            (root / "credentials.env").write_text(
                the_env_file(secret="default-file-secret"), encoding="utf-8")
            wb_auth.company_client()
        self.assertEqual(SECRET, built[0]["client_secret"])

    def test_the_secret_in_config_json_is_never_read(self):
        """config.json is not a place for the secret: a secret written
        there by hand counts as missing."""
        with a_machine(config=app_config(AZURE_CLIENT_SECRET=SECRET,
                                         AZURE_TENANT_ID=TENANT,
                                         AZURE_CLIENT_ID=CLIENT)), \
                a_fake_azure() as built, a_client_trap() as seen:
            with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                wb_auth.company_client()
        self.assertIn("AZURE_CLIENT_SECRET is missing", str(stop.exception))
        self.assertEqual(([], []), (built, seen))

    def test_mai_team_name_is_another_name_for_the_team(self):
        with a_machine(config=app_config(), env_file=the_env_file(),
                       environ={"MAI_TEAM_NAME": "mai-team"}), \
                a_fake_azure(), a_client_trap() as seen:
            os.environ.pop("WB_TEAM_NAME")
            wb_auth.company_client()
        self.assertEqual("mai-team", seen[0]["default_headers"]["x-team-name"])
        # The other direction: WB_TEAM_NAME wins when both are set.
        with a_machine(environ={"MAI_TEAM_NAME": "mai-team"}):
            self.assertEqual("gld-test", wb_auth.team_name())


class TestAMissingValueIsNamedAndNoClientIsBuilt(unittest.TestCase):

    def stopped(self, **machine) -> tuple[str, list, list]:
        with a_machine(**machine), a_fake_azure() as built, \
                a_client_trap() as seen:
            with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                wb_auth.company_client()
        return str(stop.exception), built, seen

    def test_each_missing_azure_value_is_named(self):
        for name in wb_auth.APP_VARIABLES:
            lines = [line for line in the_env_file().splitlines()
                     if not line.split("=")[0].endswith(name)]
            with self.subTest(name=name):
                text, built, seen = self.stopped(
                    config=app_config(), env_file="\n".join(lines))
                self.assertIn(f"{name} is missing", text)
                self.assertIn("No model call was made", text)
                self.assertEqual(([], []), (built, seen))
                for other in set(wb_auth.APP_VARIABLES) - {name}:
                    self.assertNotIn(f"{other} is missing", text)

    def test_a_missing_scope_is_named(self):
        text, built, seen = self.stopped(config={"WB_AUTH_METHOD": "app"},
                                         env_file=the_env_file())
        self.assertIn("WB_AUTH_SCOPE is not set", text)
        self.assertEqual(([], []), (built, seen))

    def test_no_credentials_file_names_all_three(self):
        text, built, seen = self.stopped(config=app_config())
        for name in wb_auth.APP_VARIABLES:
            self.assertIn(f"{name} is missing", text)
        self.assertEqual(([], []), (built, seen))

    def test_an_unreadable_file_is_named_by_its_path(self):
        # CHANGED (2026-10-01, verifier round 1): the test asserted that
        # the path was absent from the text. It now asserts that the text
        # names the exact path. The brief's Addition, item 1, which the
        # owner asked for ("the env file has to be referenced correctly"):
        # "A missing file names the exact path it looked for". The path is
        # not a secret. The secret tests below still prove that no line of
        # the file shows.
        text, built, seen = self.stopped(
            config=app_config(WB_CREDENTIALS_FILE="/no/such/folder/app.env"))
        self.assertIn("the credentials file /no/such/folder/app.env cannot "
                      "be read (FileNotFoundError)", text)
        self.assertEqual(([], []), (built, seen))

    def test_no_setting_and_no_default_file_names_the_default_path(self):
        with a_machine(config=app_config()) as root, a_fake_azure() as built, \
                a_client_trap() as seen:
            with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                wb_auth.company_client()
        text = str(stop.exception)
        self.assertIn(f"the credentials file {root / 'credentials.env'} "
                      "cannot be read (FileNotFoundError)", text)
        for name in wb_auth.APP_VARIABLES:
            self.assertIn(f"{name} is missing", text)
        self.assertEqual(([], []), (built, seen))

    def test_a_missing_package_says_how_to_install_it(self):
        with a_machine(config=app_config(), env_file=the_env_file()), \
                no_azure(), a_client_trap() as seen:
            with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                wb_auth.company_client()
        self.assertIn("the azure-identity package is not installed "
                      "(pip install azure-identity)", str(stop.exception))
        self.assertEqual([], seen)

    def test_an_empty_app_token_never_lets_a_personal_key_stand_in(self):
        for token in ("", "  ", None):
            with self.subTest(token=token), \
                    a_machine(config=app_config(), env_file=the_env_file(),
                              environ={"OPENAI_API_KEY": "fake-personal"}), \
                    a_fake_azure(token=token), a_client_trap() as seen:
                with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                    wb_auth.company_client()
                self.assertIn("returned no token", str(stop.exception))
                self.assertEqual([], seen)


class TestTheCredentialsFileReader(unittest.TestCase):

    def test_comments_export_quotes_and_inline_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.env"
            path.write_text(
                "\n# a comment\n   \n"
                "export AZURE_TENANT_ID = 'tenant one'\n"
                'AZURE_CLIENT_ID="client # not a comment"\n'
                "AZURE_CLIENT_SECRET=plain # a comment\n"
                "OTHER=never-returned\n"
                "not a pair\n"
                "AZURE_TENANT_ID=later-line-wins\n", encoding="utf-8")
            found = wb_auth.read_credentials_file(path, wb_auth.APP_VARIABLES)
        self.assertEqual({"AZURE_TENANT_ID": "later-line-wins",
                          "AZURE_CLIENT_ID": "client # not a comment",
                          "AZURE_CLIENT_SECRET": "plain"}, found)

    def test_only_the_asked_names_come_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.env"
            path.write_text(the_env_file(), encoding="utf-8")
            found = wb_auth.read_credentials_file(path, ["AZURE_CLIENT_ID"])
        self.assertEqual({"AZURE_CLIENT_ID": CLIENT}, found)


# ---------------------------------------------------------------------------
# 2. the secret never shows
# ---------------------------------------------------------------------------


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(self.format(record))


class TestTheSecretNeverShows(unittest.TestCase):
    """The sentinel secret is in the .env file and nowhere else: not on
    the screen, not in a log, not in an exception or its traceback, and
    not in a file the code saved."""

    def setUp(self) -> None:
        self.log = _Capture()
        root = logging.getLogger()
        self.held_level = root.level
        root.addHandler(self.log)
        root.setLevel(logging.DEBUG)
        self.addCleanup(root.removeHandler, self.log)
        self.addCleanup(root.setLevel, self.held_level)

    def assert_nowhere(self, root: Path, *texts: str) -> None:
        for text in (*texts, *self.log.records):
            self.assertNotIn(SECRET, text)
        for path in Path(root).rglob("*"):
            if path.is_file() and path.name != "app.env":
                self.assertNotIn(SECRET.encode(), path.read_bytes(), path)

    def test_an_azure_error_that_quotes_the_secret_is_folded(self):
        """The fake error text holds the secret, the tenant and the scope.
        The error the person sees names the class only, and it is not
        chained, so a traceback does not show the text either."""
        error = RuntimeError(f"AADSTS7000215: invalid secret {SECRET} for "
                             f"{TENANT} and {SCOPE}")
        with a_machine(config=app_config(), env_file=the_env_file()) as root, \
                a_fake_azure(fail=error) as built, a_client_trap() as seen:
            with self.assertRaises(wb_auth.CompanyAuthError) as stop:
                wb_auth.company_client()
            text = str(stop.exception)
            shown = "".join(traceback.format_exception(stop.exception))
            self.assert_nowhere(root, text, repr(stop.exception), shown)
        self.assertIn("the App sign-in failed (RuntimeError)", text)
        self.assertIn("even on the VPN", text)
        for value in (TENANT, SCOPE, "AADSTS"):
            self.assertNotIn(value, shown)
        self.assertTrue(built[0]["closed"])
        self.assertEqual([], seen)

    def test_a_whole_app_launch_shows_no_secret(self):
        """The question, the answer, the client, a failed second sign-in
        and the interview: every screen line and every saved file."""
        out = io.StringIO()
        answers = iter(["a"])
        with a_machine(config=app_config(), env_file=the_env_file()) as root, \
                a_fake_azure(), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            method, stop = gateway_sign_in.settle(
                None, ask=lambda prompt: next(answers), keyboard=True)
            client = wb_auth.company_client()
            with a_fake_azure(fail=ValueError(SECRET)):
                with self.assertRaises(wb_auth.CompanyAuthError) as failed:
                    wb_auth.company_client()
            replies = iter(["", "", "", "", "", "", "no"])
            with mock.patch("builtins.input",
                            lambda prompt="": next(replies)), \
                    mock.patch("shortcut.offer", return_value=[]):
                gld_settings.configure()
            self.assert_nowhere(root, out.getvalue(), str(failed.exception),
                                repr(vars(client)))
        self.assertEqual(("app", ""), (method, stop))

    def test_the_scan_finds_the_secret_when_it_is_there(self):
        """The other direction: the check above would catch a leak."""
        with a_machine() as root:
            (root / "leak.txt").write_text(f"x {SECRET} y", encoding="utf-8")
            with self.assertRaises(AssertionError):
                self.assert_nowhere(root)
            with self.assertRaises(AssertionError):
                self.assert_nowhere(Path(root) / "none", f"said {SECRET}")

    def test_config_json_refuses_the_secret(self):
        with a_machine() as root:
            with self.assertRaises(ValueError) as refused:
                gld_settings.save({"AZURE_CLIENT_SECRET": SECRET})
            self.assertNotIn(SECRET, str(refused.exception))
            self.assertNotIn(SECRET, (root / "config.json").read_text())
            # The other direction: an ordinary setting still saves.
            gld_settings.save({"WB_AUTH_SCOPE": SCOPE})
            self.assertEqual(SCOPE, json.loads(
                (root / "config.json").read_text())["WB_AUTH_SCOPE"])


# ---------------------------------------------------------------------------
# 3. the question
# ---------------------------------------------------------------------------


class Asked:
    """A scripted keyboard. None is the end of input."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        answer = self.answers.pop(0) if self.answers else None
        if answer is None:
            raise EOFError
        return answer


def trap(prompt: str = "") -> str:
    raise AssertionError(f"the question was asked: {prompt}")


class TestTheQuestion(unittest.TestCase):

    def settle(self, flag=None, ask=trap, keyboard=True):
        lines: list[str] = []
        result = gateway_sign_in.settle(flag, ask=ask, say=lines.append,
                                        keyboard=keyboard)
        return result, lines

    def test_the_warning_comes_before_the_question_and_both_choices(self):
        with a_machine():
            ask = Asked("d")
            (method, stop), lines = self.settle(ask=ask)
            chosen = os.environ.get(wb_auth.SIGN_IN_ENV)
        self.assertEqual(("desktop", ""), (method, stop))
        self.assertEqual("desktop", chosen)
        self.assertEqual(gateway_sign_in.WARNING, lines[0])
        self.assertEqual(gateway_sign_in.QUESTION, lines[1])
        self.assertEqual(
            "App works only on the World Bank network. It does not work "
            "outside the World Bank network, even on the VPN.", lines[0])
        self.assertEqual(
            "This run will use model tokens. Choose the sign-in to the "
            "gateway: [a] App or [d] Desktop.", lines[1])
        self.assertEqual(["Type a or d. Enter keeps Desktop: "], ask.prompts)

    def test_a_chooses_app(self):
        with a_machine(config={"WB_AUTH_SCOPE": SCOPE},
                       env_file=the_env_file()), a_fake_azure():
            (method, stop), _ = self.settle(ask=Asked("A"))
            self.assertEqual("app", os.environ[wb_auth.SIGN_IN_ENV])
        self.assertEqual(("app", ""), (method, stop))

    def test_enter_takes_the_setting(self):
        for setting, expected in ((None, "desktop"), ("app", "app"),
                                  ("desktop", "desktop")):
            config = {"WB_AUTH_SCOPE": SCOPE}
            if setting:
                config["WB_AUTH_METHOD"] = setting
            with self.subTest(setting=setting), \
                    a_machine(config=config, env_file=the_env_file()), \
                    a_fake_azure():
                ask = Asked("")
                (method, _), _ = self.settle(ask=ask)
                self.assertEqual(expected, method)
                self.assertIn(f"Enter keeps {expected.title()}",
                              ask.prompts[0])

    def test_another_answer_asks_again_and_three_stop_the_launch(self):
        with a_machine():
            (method, _), lines = self.settle(ask=Asked("x", "d"))
            self.assertEqual("desktop", method)
            self.assertIn("Type a for App or d for Desktop.", lines)
            os.environ.pop(wb_auth.SIGN_IN_ENV)
            ask = Asked("x", "y", "z", "a")
            (method, stop), _ = self.settle(ask=ask)
            self.assertNotIn(wb_auth.SIGN_IN_ENV, os.environ)
        self.assertEqual(gateway_sign_in.NO_ANSWER, stop)
        self.assertEqual(3, len(ask.prompts))

    def test_the_flag_answers_with_no_prompt(self):
        with a_machine():
            (method, stop), lines = self.settle(flag="desktop")
            self.assertEqual("desktop", os.environ[wb_auth.SIGN_IN_ENV])
        self.assertEqual(("desktop", ""), (method, stop))
        self.assertEqual(["Gateway sign-in: Desktop (--sign-in desktop)."],
                         lines)
        with a_machine(config={"WB_AUTH_SCOPE": SCOPE},
                       env_file=the_env_file()), a_fake_azure():
            (method, stop), lines = self.settle(flag="app")
        self.assertEqual(("app", ""), (method, stop))
        self.assertNotIn(gateway_sign_in.QUESTION, lines)

    def test_the_end_of_input_takes_the_setting(self):
        for config, expected, why in (
                ({}, "desktop", "the default, because WB_AUTH_METHOD is "
                                "not set"),
                (app_config(), "app", "from WB_AUTH_METHOD in the settings"),
                ({"WB_AUTH_METHOD": "desktop"}, "desktop",
                 "from WB_AUTH_METHOD in the settings")):
            with self.subTest(config=config), \
                    a_machine(config=config, env_file=the_env_file()), \
                    a_fake_azure():
                (method, stop), lines = self.settle(ask=Asked(None))
                self.assertEqual((expected, ""), (method, stop))
                self.assertEqual(
                    f"No person is at the keyboard, so the gateway sign-in "
                    f"is {expected.title()}, {why}.", lines[-1])
                self.assertEqual(expected, os.environ[wb_auth.SIGN_IN_ENV])

    def test_no_keyboard_asks_nothing_and_says_one_line(self):
        with a_machine(config=app_config(), env_file=the_env_file()), \
                a_fake_azure():
            (method, stop), lines = self.settle(keyboard=False)
        self.assertEqual(("app", ""), (method, stop))
        self.assertEqual(["No person is at the keyboard, so the gateway "
                          "sign-in is App, from WB_AUTH_METHOD in the "
                          "settings."], lines)

    def test_a_closed_input_is_no_keyboard(self):
        with mock.patch.object(sys, "stdin", None):
            self.assertFalse(gateway_sign_in.has_keyboard())
        with mock.patch.object(sys, "stdin", io.StringIO("a\n")):
            self.assertFalse(gateway_sign_in.has_keyboard())

    def test_a_launch_inside_a_launch_does_not_ask_again(self):
        with a_machine(environ={wb_auth.SIGN_IN_ENV: "desktop"}):
            (method, stop), lines = self.settle()
        self.assertEqual(("desktop", ""), (method, stop))
        self.assertEqual(["Gateway sign-in: Desktop, as chosen at the start "
                          "of this run."], lines)

    def test_a_child_process_reads_the_answer_and_never_asks(self):
        """The parent answers a; a real child process gets App from
        wb_auth with no question, and its own settle asks nothing."""
        child = ("import sys, wb_auth, gateway_sign_in; "
                 "print(wb_auth.sign_in_method()); "
                 "print(gateway_sign_in.settle(None, ask=lambda p: "
                 "sys.exit('the child asked'), keyboard=True))")
        with a_machine(config={"WB_AUTH_SCOPE": SCOPE},
                       env_file=the_env_file()), a_fake_azure():
            (method, _), _ = self.settle(ask=Asked("a"))
            child_env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                             PYTHONPATH=str(READINESS))
            done = subprocess.run([sys.executable, "-c", child],
                                  capture_output=True, text=True,
                                  env=child_env, stdin=subprocess.DEVNULL,
                                  timeout=60)
        self.assertEqual("app", method)
        lines = done.stdout.splitlines()
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("app", lines[0])
        self.assertIn("as chosen at the start of this run", lines[1])
        # The child stops on the missing package: it has no fake azure.
        self.assertIn("azure-identity package is not installed", lines[2])
        self.assertNotIn("the child asked", done.stdout + done.stderr)

    def test_app_with_a_missing_value_stops_and_names_it(self):
        with a_machine(config={"WB_AUTH_SCOPE": SCOPE}), a_fake_azure():
            (method, stop), _ = self.settle(ask=Asked("a"))
            self.assertNotIn(wb_auth.SIGN_IN_ENV, os.environ)
        self.assertEqual("app", method)
        self.assertTrue(stop.startswith("The App sign-in cannot start: "))
        for name in wb_auth.APP_VARIABLES:
            self.assertIn(f"{name} is missing", stop)
        self.assertIn("No model call was made", stop)
        # The other direction: Desktop with the same machine goes on.
        with a_machine(config={"WB_AUTH_SCOPE": SCOPE}), a_fake_azure():
            (method, stop), _ = self.settle(ask=Asked("d"))
        self.assertEqual(("desktop", ""), (method, stop))

    def test_an_unknown_setting_stops_the_question(self):
        with a_machine(config={"WB_AUTH_METHOD": "phone"}):
            (method, stop), lines = self.settle(ask=trap)
        self.assertEqual("", method)
        self.assertIn("WB_AUTH_METHOD must be app or desktop", stop)
        self.assertNotIn("phone", stop)


class TestTheCredentialsFilePlace(unittest.TestCase):
    """The brief's Addition, item 2: a credentials file inside a git folder
    or a OneDrive folder gets one warning line, never a refusal."""

    def settle(self, flag=None, ask=trap, keyboard=True):
        lines: list[str] = []
        result = gateway_sign_in.settle(flag, ask=ask, say=lines.append,
                                        keyboard=keyboard)
        return result, lines

    def place(self, root: Path, *parts: str, git: str = "") -> dict:
        """A credentials file at root/parts, with a git folder at
        root/git when ``git`` is given. Returns the settings for App."""
        if git:
            folder = root / git
            folder.mkdir(parents=True, exist_ok=True)
            done = subprocess.run(["git", "init", "-q", str(folder)],
                                  capture_output=True, timeout=60)
            self.assertEqual(0, done.returncode, done.stderr)
        path = root.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(the_env_file(), encoding="utf-8")
        return app_config(WB_CREDENTIALS_FILE=str(path))

    def warning(self, root: Path, place: str) -> str:
        return (f"The credentials file is inside {place}. It can be "
                f"committed or synced. Move it to "
                f"{root / 'credentials.env'}.")

    def test_a_git_folder_and_a_onedrive_folder_are_warned(self):
        for parts, git, place in (
                (("clone", "Codes", "c.env"), "clone", "a git folder"),
                (("OneDrive - WBG", "c.env"), "", "a OneDrive folder"),
                (("Library", "CloudStorage", "OneDrive-WBG", "c.env"), "",
                 "a OneDrive folder"),
                (("OneDrive - WBG", "repo", "c.env"), "OneDrive - WBG/repo",
                 "a git folder and a OneDrive folder")):
            with self.subTest(place=place, parts=parts), \
                    a_machine() as root, a_fake_azure():
                (root / "config.json").write_text(json.dumps(
                    self.place(root, *parts, git=git)), encoding="utf-8")
                (method, stop), lines = self.settle("app")
                self.assertEqual(("app", ""), (method, stop))
                self.assertEqual(["Gateway sign-in: App (--sign-in app).",
                                  self.warning(root, place)], lines)
                self.assertEqual("app", os.environ[wb_auth.SIGN_IN_ENV])

    def test_a_git_worktree_file_counts_as_a_git_folder(self):
        with a_machine() as root, a_fake_azure():
            (root / "tree").mkdir()
            (root / "tree" / ".git").write_text("gitdir: /elsewhere\n")
            (root / "config.json").write_text(json.dumps(
                self.place(root, "tree", "c.env")), encoding="utf-8")
            (method, stop), lines = self.settle("app")
            self.assertEqual(("app", ""), (method, stop))
            self.assertIn(self.warning(root, "a git folder"), lines)

    def test_a_safe_place_and_desktop_are_not_warned(self):
        """The other direction: the default file, a file in a plain
        folder, and a Desktop answer get no warning line."""
        with a_machine(config=app_config()) as root, a_fake_azure():
            (root / "credentials.env").write_text(the_env_file(),
                                                  encoding="utf-8")
            (method, stop), lines = self.settle("app")
            self.assertEqual(("app", ""), (method, stop))
            self.assertEqual(["Gateway sign-in: App (--sign-in app)."], lines)
        with a_machine() as root, a_fake_azure():
            (root / "config.json").write_text(json.dumps(
                self.place(root, "bank", "notes", "c.env")), encoding="utf-8")
            (_, stop), lines = self.settle("app")
            self.assertEqual("", stop)
            self.assertEqual(1, len(lines))
        with a_machine() as root, a_fake_azure():
            (root / "config.json").write_text(json.dumps(
                self.place(root, "clone", "c.env", git="clone")),
                encoding="utf-8")
            (method, _), lines = self.settle("desktop")
            self.assertEqual("desktop", method)
            self.assertEqual(["Gateway sign-in: Desktop (--sign-in desktop)."],
                             lines)

    def test_the_question_shows_it_before_the_answer_and_once(self):
        with a_machine() as root, a_fake_azure():
            (root / "config.json").write_text(json.dumps(
                self.place(root, "OneDrive - WBG", "c.env")), encoding="utf-8")
            (method, stop), lines = self.settle(ask=Asked("a"))
        self.assertEqual(("app", ""), (method, stop))
        self.assertEqual([gateway_sign_in.WARNING,
                          self.warning(root, "a OneDrive folder"),
                          gateway_sign_in.QUESTION], lines)

    def test_no_keyboard_with_app_shows_it_and_a_child_does_not_repeat_it(self):
        with a_machine() as root, a_fake_azure():
            (root / "config.json").write_text(json.dumps(
                self.place(root, "clone", "c.env", git="clone")),
                encoding="utf-8")
            (method, stop), lines = self.settle(keyboard=False)
            self.assertEqual(("app", ""), (method, stop))
            self.assertEqual(self.warning(root, "a git folder"), lines[-1])
            self.assertEqual(2, len(lines))
            # The child: the launch that started it already said it.
            (method, stop), lines = self.settle()
            self.assertEqual(("app", ""), (method, stop))
            self.assertEqual(["Gateway sign-in: App, as chosen at the start "
                              "of this run."], lines)


# ---------------------------------------------------------------------------
# 4. the launches
# ---------------------------------------------------------------------------


def _survey(tmp: Path) -> Path:
    survey = tmp / "TST_2020_LFS"
    (survey / "TST_2020_LFS_V01_M" / "Data" / "Stata").mkdir(parents=True)
    (survey / "TST_2020_LFS_V01_M" / "Doc").mkdir()
    (survey / "TST_2020_LFS_V01_M_V01_A_GLD").mkdir()
    return survey


class _Stop(Exception):
    pass


class TestTheReadinessLaunch(unittest.TestCase):
    """harmonization-readiness asks before its first step, and only when
    a model call is possible."""

    def setUp(self) -> None:
        ui.force_plain()

    def launch(self, *flags, backend="wb_gateway", settle=None):
        order: list[str] = []

        def first_step(name, cmd, **kwargs):
            order.append(f"step {name}")
            raise _Stop()

        def recorded(flag, **kwargs):
            order.append(f"settle {flag}")
            return settle or ("desktop", "")

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, a_machine():
            argv = ["run_readiness.py", str(_survey(Path(tmp))), *flags]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(run_readiness, "ensure_dependencies"), \
                    mock.patch.object(run_readiness, "detect_model_backend",
                                      return_value=backend), \
                    mock.patch.object(run_readiness, "run_step",
                                      side_effect=first_step), \
                    mock.patch.object(gateway_sign_in, "settle",
                                      side_effect=recorded), \
                    contextlib.redirect_stdout(out):
                try:
                    run_readiness.main()
                    code = 0
                except _Stop:
                    code = None
                except SystemExit as stop:
                    code = stop.code
        return order, code, out.getvalue()

    def test_the_question_comes_before_the_first_step(self):
        order, _, _ = self.launch()
        self.assertEqual(["settle None", "step data-check"], order)

    def test_the_flag_reaches_the_question(self):
        order, _, _ = self.launch("--sign-in", "app")
        self.assertEqual("settle app", order[0])

    # CHANGED (2026-10-27, check audit): the test was
    # test_an_app_stop_ends_the_launch_before_any_step, and the launch ended
    # with exit code 1 before data-check. The stop is a flag now: the free
    # steps run, and the model steps are skipped. The owner: "checks flag,
    # never block". Without a sign-in, no model call happens anyway.
    def test_an_app_stop_is_a_flag_and_the_free_steps_run(self):
        order, code, out = self.launch(settle=("app", "The App sign-in "
                                               "cannot start: X is missing."))
        self.assertEqual(["settle None", "step data-check"], order)
        self.assertIsNone(code)
        said = " ".join(out.split())
        self.assertIn("The App sign-in cannot start: X is missing. "
                      + gateway_sign_in.SKIP_MODEL_STEPS, said)
        self.assertEqual(gateway_sign_in.NOT_SIGNED_IN,
                         run_readiness.agent_offer_reason(False, None))
        run_readiness._MODEL_OFF.clear()

    # Added 2026-10-27 (check audit): the other direction. A sign-in that
    # completes leaves the model steps on.
    def test_a_sign_in_that_completes_leaves_the_model_steps_on(self):
        order, _, out = self.launch()
        self.assertEqual(["settle None", "step data-check"], order)
        self.assertNotIn(gateway_sign_in.SKIP_MODEL_STEPS, " ".join(out.split()))
        self.assertEqual({}, run_readiness._MODEL_OFF)

    def test_the_launches_with_no_model_call_do_not_ask(self):
        for flags, backend in ((("--no-docs", "--no-chat"), "wb_gateway"),
                               ((), None)):
            with self.subTest(flags=flags, backend=backend):
                order, _, _ = self.launch(*flags, backend=backend)
                self.assertEqual(["step data-check"], order)
        # The other direction: one of the two flags alone still asks.
        for flags in (("--no-docs",), ("--no-chat",)):
            with self.subTest(flags=flags):
                order, _, _ = self.launch(*flags)
                self.assertEqual("settle None", order[0])

    def test_configure_and_help_do_not_ask(self):
        with mock.patch.object(gateway_sign_in, "settle", side_effect=trap), \
                mock.patch.object(gld_settings, "configure") as configure, \
                mock.patch.object(sys, "argv",
                                  ["run_readiness.py", "--configure"]):
            run_readiness.main()
        configure.assert_called_once()
        with mock.patch.object(gateway_sign_in, "settle", side_effect=trap), \
                mock.patch.object(sys, "argv", ["run_readiness.py", "--help"]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit) as stop:
                run_readiness.main()
        self.assertEqual(0, stop.exception.code)
        self.assertIn("--sign-in {app,desktop}", out.getvalue())

    def test_the_rule_of_the_question(self):
        args = lambda **kw: types.SimpleNamespace(  # noqa: E731
            **{"docs_live": None, "no_chat": False, **kw})
        self.assertTrue(run_readiness.asks_sign_in(args(), "wb_gateway"))
        self.assertFalse(run_readiness.asks_sign_in(args(), None))
        self.assertFalse(run_readiness.asks_sign_in(
            args(docs_live=False, no_chat=True), "wb_gateway"))
        self.assertTrue(run_readiness.asks_sign_in(
            args(docs_live=True, no_chat=True), "wb_gateway"))


class TestThePrepLaunch(unittest.TestCase):
    """harmonization-prep asks after its gate and before any model step,
    and its agent gets the answer."""

    def setUp(self) -> None:
        ui.force_plain()

    def launch(self, *flags, backend="wb_gateway", asked=None,
               keyboard=False, machine=None):
        started: list[tuple] = []

        def child(command, *args, **kwargs):
            started.append((command, os.environ.get(wb_auth.SIGN_IN_ENV)))
            return types.SimpleNamespace(returncode=0)

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, a_machine(**(machine or {})), \
                a_fake_azure(), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=backend), \
                mock.patch.object(prep.subprocess, "run", side_effect=child), \
                mock.patch.object(ui, "ask", side_effect=asked or trap), \
                mock.patch.object(gateway_sign_in, "has_keyboard",
                                  return_value=keyboard), \
                contextlib.redirect_stdout(out):
            code = prep.main([str(_survey(Path(tmp))), "--no-install",
                              "--no-short-paths", *flags])
        return code, started, out.getvalue()

    def test_the_agent_gets_the_answer_of_the_question(self):
        code, started, out = self.launch(
            "--chat-only", asked=Asked("a"), keyboard=True,
            machine={"config": {"WB_AUTH_SCOPE": SCOPE},
                     "env_file": the_env_file()})
        self.assertEqual(0, code, out)
        self.assertIn(gateway_sign_in.WARNING, out)
        self.assertIn(gateway_sign_in.QUESTION, out)
        self.assertEqual(1, len(started))
        self.assertTrue(str(started[0][0][1]).endswith("readiness_chat.py"))
        self.assertEqual("app", started[0][1])

    def test_the_flag_answers_with_no_prompt(self):
        code, started, out = self.launch("--chat-only", "--sign-in",
                                         "desktop", keyboard=True)
        self.assertEqual(0, code, out)
        self.assertNotIn(gateway_sign_in.QUESTION, out)
        self.assertEqual("desktop", started[0][1])

    def test_no_keyboard_takes_the_setting(self):
        code, started, out = self.launch("--chat-only")
        self.assertEqual(0, code, out)
        self.assertIn("No person is at the keyboard, so the gateway sign-in "
                      "is Desktop", out)
        self.assertEqual("desktop", started[0][1])

    def test_an_app_stop_opens_no_agent(self):
        code, started, out = self.launch(
            "--chat-only", "--sign-in", "app",
            machine={"env_file": the_env_file()})
        self.assertEqual(1, code)
        self.assertEqual([], started)
        self.assertIn("WB_AUTH_SCOPE is not set", out)

    def test_a_whole_run_asks_after_the_gate_and_before_the_steps(self):
        # CHANGED (2026-10-01, verifier round 1): the test asserted only
        # that the first step was reached, so a run without the question
        # passed too. It now also asserts that the question (a person at
        # the keyboard) or the no-keyboard line (no person) showed before
        # the first step, and that the answer was in the environment.
        # Owner: "it should ask everytime we launch the
        # harmonization-readiness or prep or harmonization".
        for keyboard, asked, shown in (
                (True, Asked("d"), (gateway_sign_in.WARNING,
                                    gateway_sign_in.QUESTION)),
                (False, None, ("No person is at the keyboard, so the "
                               "gateway sign-in is Desktop",))):
            seen: list[tuple[str, str | None]] = []

            def first_step(*args, **kwargs):
                seen.append((sys.stdout.getvalue(),
                             os.environ.get(wb_auth.SIGN_IN_ENV)))
                raise _Stop()

            # CHANGED (2026-10-02, landing on the one readiness rule):
            # prep's gate now calls decide_readiness, the rule that the
            # readiness chat also uses, so the test makes that rule say
            # ready in place of readiness_gate. Owner: "That should be the
            # same mechanism for the harmonization-prep to know im ready
            # for prep". The assertions do not change.
            with self.subTest(keyboard=keyboard), \
                    mock.patch.object(prep, "decide_readiness",
                                      return_value=readiness_rule.Readiness()), \
                    mock.patch.object(prep, "_find_stata_dir",
                                      side_effect=first_step):
                with self.assertRaises(_Stop):
                    self.launch(asked=asked, keyboard=keyboard)
                self.assertEqual(1, len(seen))
                screen, chosen = seen[0]
                for line in shown:
                    self.assertIn(line, screen)
                self.assertEqual("desktop", chosen)
        # The other direction: the gate stops an early run before the
        # question.
        code, started, out = self.launch()
        self.assertEqual(1, code)
        self.assertIn("not run:", out)
        self.assertNotIn("Gateway sign-in", out)
        self.assertNotIn("No person is at the keyboard", out)

    def test_the_short_form_is_a_child_and_asks_nothing(self):
        """GLD_PILOT=1: prep is a child of the pilot. It asks nothing and
        prints nothing, and the agent takes the answer of its parent."""
        with mock.patch.dict(os.environ, {"GLD_PILOT": "1"}), \
                mock.patch.object(gateway_sign_in, "settle", side_effect=trap):
            code, started, out = self.launch("--chat-only", keyboard=True)
            self.assertEqual((0, 1), (code, len(started)), out)
            self.assertNotIn("sign-in", out)
            code, started, out = self.launch(
                "--chat-only", keyboard=True,
                machine={"environ": {wb_auth.SIGN_IN_ENV: "app"}})
        self.assertEqual(0, code, out)
        self.assertEqual("app", started[0][1])

    def test_the_launches_with_no_model_call_do_not_ask(self):
        with mock.patch.object(gateway_sign_in, "settle", side_effect=trap), \
                mock.patch.object(prep, "build_the_profiles",
                                  return_value=None):
            code, _, out = self.launch("--profiles-only")
            self.assertEqual(0, code, out)
            # The doc check of the new order is a model step too, so a
            # launch with every billable step off also gives --no-docs.
            code, started, out = self.launch("--force", "--no-chat",
                                             "--no-classify", "--no-assemble",
                                             "--no-profile", "--no-docs")
            self.assertEqual(0, code, out)
            code, _, out = self.launch("--force", backend=None)
            self.assertEqual(1, code, out)  # Required model steps cannot run.
            code, _, out = self.launch("--chat-only", backend=None)
            self.assertEqual(1, code, out)
        with mock.patch.object(gateway_sign_in, "settle", side_effect=trap), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit) as stop:
                prep.main(["--help"])
        self.assertEqual(0, stop.exception.code)
        self.assertIn("--sign-in {app,desktop}", out.getvalue())

    def test_the_rule_of_the_question(self):
        def args(**kw):
            return types.SimpleNamespace(**{
                "profiles_only": False, "chat_only": False, "no_chat": False,
                "classify_live": None, "assemble_live": None,
                "profile_live": None, "labels_live": None, **kw})

        off = dict(no_chat=True, classify_live=False, assemble_live=False)
        self.assertFalse(prep.asks_sign_in(args(), None))
        self.assertFalse(prep.asks_sign_in(args(profiles_only=True), "x"))
        self.assertTrue(prep.asks_sign_in(args(chat_only=True), "x"))
        self.assertTrue(prep.asks_sign_in(args(), "x"))
        self.assertFalse(prep.asks_sign_in(args(**off, profile_live=False), "x"))
        self.assertFalse(prep.asks_sign_in(args(**off, labels_live=False), "x"))
        # Each billable step left on still asks.
        self.assertTrue(prep.asks_sign_in(args(**off), "x"))
        for name in off:
            on = {**off, name: None if name != "no_chat" else False}
            self.assertTrue(prep.asks_sign_in(
                args(**on, profile_live=False), "x"), name)


# ---------------------------------------------------------------------------
# 5. --configure
# ---------------------------------------------------------------------------


class TestTheInterview(unittest.TestCase):

    def interview(self, *answers) -> tuple[dict, list[str], str]:
        prompts: list[str] = []
        replies = iter(answers)

        def fake_input(prompt=""):
            prompts.append(prompt)
            return next(replies)

        out = io.StringIO()
        with a_machine() as root, \
                mock.patch("builtins.input", fake_input), \
                mock.patch("shortcut.offer", return_value=[]), \
                contextlib.redirect_stdout(out):
            gld_settings.configure()
            saved = json.loads((root / "config.json").read_text())
        return saved, prompts, out.getvalue()

    def test_it_asks_the_three_sign_in_settings(self):
        saved, prompts, _ = self.interview(
            "gld-test", "", "", "a", "~/bank/app.env", SCOPE)
        self.assertEqual("app", saved["WB_AUTH_METHOD"])
        self.assertEqual("~/bank/app.env", saved["WB_CREDENTIALS_FILE"])
        self.assertEqual(SCOPE, saved["WB_AUTH_SCOPE"])
        self.assertIn("app or desktop", prompts[3])
        self.assertIn("[desktop]", prompts[3])
        self.assertIn("WB_AUTH_METHOD", gld_settings.KNOWN_KEYS)
        self.assertIn("WB_CREDENTIALS_FILE", gld_settings.KNOWN_KEYS)
        self.assertIn("WB_AUTH_SCOPE", gld_settings.KNOWN_KEYS)

    def test_it_never_asks_or_saves_the_secret(self):
        saved, prompts, _ = self.interview("gld-test", "", "", "", "", "")
        self.assertEqual(6, len(prompts))
        for key in wb_auth.APP_VARIABLES:
            self.assertNotIn(key, saved)
        for prompt in prompts:
            self.assertNotRegex(prompt, r"(?i)type .*secret|secret\s*\[")
        self.assertEqual("desktop", saved["WB_AUTH_METHOD"])

    def test_an_unknown_method_keeps_the_old_one(self):
        saved, _, out = self.interview("gld-test", "", "", "phone", "", "")
        self.assertEqual("desktop", saved["WB_AUTH_METHOD"])
        self.assertIn("the sign-in must be app or desktop", out)


if __name__ == "__main__":
    unittest.main()
