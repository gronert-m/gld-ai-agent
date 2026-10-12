"""World Bank model access, the only model route this pipeline has.

The bank's gateway (maifactory) speaks the OpenAI protocol behind Azure API
Management, and authenticates with a short-lived token instead of a
personal API key. This module owns that setup and nothing else, so no other
file needs to know how the bank signs a request.

Two sign-ins get the token. Both go to the same gateway:

  * Desktop: the bank's own user sign-in, ``DesktopToken`` of the internal
    ``itsai`` package. This was the only sign-in before 2026-10-01.
  * App: an application credential (client credentials). azure-identity's
    ``ClientSecretCredential`` gets a token for the scope WB_AUTH_SCOPE with
    AZURE_TENANT_ID, AZURE_CLIENT_ID and AZURE_CLIENT_SECRET. Each of the
    three comes from the environment first, then from the person's own
    credentials file: the file that WB_CREDENTIALS_FILE names, or
    ~/.gld-readiness/credentials.env (next to config.json) when that
    setting is not set. App works only on the World Bank network, and not
    on the VPN. A credentials file inside a git folder or a OneDrive folder
    gets a warning (credentials_warning), and the run goes on.

A launch of harmonization-readiness, harmonization-prep or harmonization
asks which sign-in to use (gateway_sign_in.py) and puts the answer in
GLD_GATEWAY_SIGN_IN. ``company_client`` reads that variable first, then
the setting WB_AUTH_METHOD, then uses Desktop. A child process inherits
the variable, so it never asks again.

Five rules:

  * One route. A model call goes to the bank gateway or nowhere. There is no
    personal-key route, and no code here reads a personal API key.
  * No secret in code, in argv, or in a log. The token is fetched at runtime
    and goes straight into the client. The App secret is read from the
    environment or the .env file, goes only to ClientSecretCredential, and
    is never in a message: a missing value is named by its variable, and an
    azure-identity error is named by its class only.
  * The address is checked before a client exists. The gateway address must
    be https on worldbank.org or on a host that ends in .worldbank.org. The
    client gets the address and the token explicitly, so OPENAI_BASE_URL and
    OPENAI_API_KEY in the environment change nothing.
  * The client refuses every redirect, for both sign-ins.
  * ``itsai``, ``azure.identity`` and ``openai`` are imported lazily. The
    module imports fine on a machine without them (a laptop at home, CI),
    and only ``company_client`` needs them installed.

CHANGED (2026-10-08, s-start-speed): ``shared_client`` keeps one signed-in
client for each process and gives it to each new session while it is
younger than 60 minutes. The token stays in memory only.

Settings (an environment variable, or ~/.gld-readiness/config.json):

  WB_TEAM_NAME          required - the team name the gateway bills to.
                        MAI_TEAM_NAME is accepted as another name for it
  WB_AUTH_METHOD        default "desktop" - "app" or "desktop", the default
                        answer of the sign-in question
  WB_AUTH_ENV           default "DEV_DESKTOP" - the DesktopToken environment
  WB_AUTH_SCOPE         App only - the token scope of the gateway
                        environment (DEV, QA or PROD)
  WB_CREDENTIALS_FILE   App only - the person's .env file with the three
                        AZURE_ values; default credentials.env next to
                        config.json. The secret never goes in config.json
  MAIFACTORY_BASE_URL   default the DEV gateway URL below. Must be https on
                        worldbank.org or a host that ends in .worldbank.org
  MAIFACTORY_MODEL      default "gpt-5.6-sol" - confirm with the platform team
                        that the gateway serves this name
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import gld_settings

DEFAULT_BASE_URL = "https://azapimdev.worldbank.org/maifactory/openai/"
DEFAULT_AUTH_ENV = "DEV_DESKTOP"
DEFAULT_MODEL = "gpt-5.6-sol"
# CHANGED (2026-10-03, hotfix): the time limit of one gateway request, in
# seconds. Owner, 2026-10-03: "its been checking the find result for 10
# minutes now.. whsts goin gon". The openai default is 600 seconds. A
# request that waits longer fails as a timeout, and the gateway rules of
# B4a apply: the run stops with "the gateway gave a timeout".
# CHANGED (2026-10-08): no time limit. Owner, 2026-10-08: "Why is there
# time out also?.... please stop that". None tells the openai client to wait
# until the gateway answers. Esc stops a message, and Ctrl-C stops the run.
REQUEST_TIMEOUT_SECONDS = None

# The sign-in of one launch. A launch command sets it after the sign-in
# question (gateway_sign_in.py), and every child process inherits it, so a
# child never asks again. company_client reads it before WB_AUTH_METHOD.
SIGN_IN_ENV = "GLD_GATEWAY_SIGN_IN"
APP = "app"
DESKTOP = "desktop"
DEFAULT_METHOD = DESKTOP
METHOD_NAMES = {APP: "App", DESKTOP: "Desktop"}

# The three values of the App sign-in. Each comes from the environment
# first, then from the credentials file. They are never read from
# config.json, so the secret cannot live there.
APP_VARIABLES = ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET")
# The name of the credentials file in its default place, the folder of
# config.json (~/.gld-readiness). WB_CREDENTIALS_FILE overrides it.
CREDENTIALS_NAME = "credentials.env"
NO_AZURE_IDENTITY = ("the azure-identity package is not installed "
                     "(pip install azure-identity)")
# One KEY=VALUE line of a .env file, with an optional "export ".
_ENV_LINE = re.compile(
    r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")

# The one sentence every entry point says when the team name is missing.
# The entry points check it before they build a tool, a client or a
# request, so a machine without the team name sends nothing to any model.
NO_TEAM_SENTENCE = (
    "WB_TEAM_NAME is not set, so no model call was made; set it as "
    "Codes/readiness/SETUP.md explains, or run harmonization-readiness "
    "--configure.")

# The bank's own domain. The gateway host must be this name or end in
# "." plus this name, so worldbank.org.evil.com and evilworldbank.org fail.
BANK_DOMAIN = "worldbank.org"
# A host name made only of lower-case letters, digits, dots and hyphens,
# with an optional port. Anything else (a user name before "@", a
# backslash, a space, an IPv6 bracket) is refused, because two URL parsers
# can read such an address as two different hosts.
_PLAIN_NETLOC = re.compile(r"^[a-z0-9.-]+(?::[0-9]{1,5})?$")


class CompanyAuthError(RuntimeError):
    """Company access could not be set up. The message says what to fix."""


class GatewayAddressError(CompanyAuthError):
    """The gateway address is not an https address of the bank."""


def team_name() -> str:
    """The team name from the environment or the settings file, or "".

    MAI_TEAM_NAME, the name in the bank's sample code, is accepted when
    WB_TEAM_NAME is not set.
    """
    return (gld_settings.get("WB_TEAM_NAME")
            or gld_settings.get("MAI_TEAM_NAME"))


def require_team() -> str:
    """The team name, or CompanyAuthError with NO_TEAM_SENTENCE."""
    team = team_name()
    if not team:
        raise CompanyAuthError(NO_TEAM_SENTENCE)
    return team


def company_model() -> str:
    return gld_settings.get("MAIFACTORY_MODEL", DEFAULT_MODEL)


# ---------------------------------------------------------------------------
# the sign-in method
# ---------------------------------------------------------------------------


def normal_method(text: object) -> str:
    """"app" or "desktop" for a, app, d or desktop in any case, or ""."""
    return gld_settings.METHOD_WORDS.get(str(text or "").strip().lower(), "")


def configured_method() -> str:
    """WB_AUTH_METHOD from the settings, "desktop" when it is not set.

    An unknown value raises CompanyAuthError. The message names the
    setting and not its value.
    """
    method = normal_method(gld_settings.get("WB_AUTH_METHOD", DEFAULT_METHOD))
    if not method:
        raise CompanyAuthError(
            "WB_AUTH_METHOD must be app or desktop, so no model call was "
            "made; change it with harmonization-readiness --configure.")
    return method


def sign_in_method() -> str:
    """The sign-in of this process: the choice of its launch in
    GLD_GATEWAY_SIGN_IN first, then WB_AUTH_METHOD, then Desktop."""
    chosen = os.environ.get(SIGN_IN_ENV, "").strip()
    if chosen:
        method = normal_method(chosen)
        if not method:
            raise CompanyAuthError(
                f"{SIGN_IN_ENV} must be app or desktop, so no model call "
                "was made.")
        return method
    return configured_method()


# ---------------------------------------------------------------------------
# the App sign-in (client credentials)
# ---------------------------------------------------------------------------


def default_credentials_file() -> Path:
    """The default credentials file: credentials.env next to config.json,
    ~/.gld-readiness/credentials.env on a normal machine."""
    return gld_settings.config_path().parent / CREDENTIALS_NAME


def credentials_file() -> Path:
    """The credentials file of the App sign-in: the file that
    WB_CREDENTIALS_FILE names, or the default file when it is not set."""
    named = gld_settings.get("WB_CREDENTIALS_FILE")
    return Path(named).expanduser() if named else default_credentials_file()


def credentials_place(path: str | Path) -> str:
    """"a git folder", "a OneDrive folder", both, or "" for ``path``.

    A folder that holds .git (a folder, or a file in a git worktree) above
    the file is a git folder. A folder whose name starts with OneDrive
    (Windows "OneDrive - WBG", Mac "OneDrive-WBG") is a OneDrive folder.
    The path and its real path after links are both checked. The file
    does not have to exist. Nothing is read from the file.
    """
    start = Path(path).expanduser().absolute()
    try:
        candidates = {start, start.resolve()}
    except (OSError, RuntimeError):
        candidates = {start}
    in_git = in_onedrive = False
    for candidate in candidates:
        for folder in candidate.parents:
            try:
                in_git = in_git or (folder / ".git").exists()
            except OSError:
                pass
        in_onedrive = in_onedrive or any(
            part.lower().startswith("onedrive") for part in candidate.parts)
    places = [name for name, found in (("a git folder", in_git),
                                       ("a OneDrive folder", in_onedrive))
              if found]
    return " and ".join(places)


def credentials_warning() -> str:
    """One warning line when the credentials file is inside a git folder or
    a OneDrive folder, or "". It is a warning, never a refusal."""
    place = credentials_place(credentials_file())
    if not place:
        return ""
    return (f"The credentials file is inside {place}. It can be committed "
            f"or synced. Move it to {default_credentials_file()}.")


def read_credentials_file(path: str | Path, names) -> dict[str, str]:
    """The KEY=VALUE pairs of a .env file, for the asked names only.

    Blank lines and lines that start with # are skipped. "export " before a
    name is allowed. A value in matching single or double quotes loses the
    quotes. An unquoted value ends before " #". A later line wins.

    A file that cannot be read raises CompanyAuthError. The message names
    the exact path it looked for, never a line of the file.
    """
    wanted = set(names)
    where = Path(path).expanduser().absolute()
    try:
        text = where.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise CompanyAuthError(
            f"the credentials file {where} cannot be read "
            f"({type(exc).__name__})") from None
    found: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _ENV_LINE.match(line)
        if not match or match.group(1) not in wanted:
            continue
        value = match.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()
        found[match.group(1)] = value.strip()
    return found


def azure_identity_installed() -> bool:
    """Whether azure.identity can be imported, without importing it."""
    if sys.modules.get("azure.identity") is not None:
        return True
    try:
        return importlib.util.find_spec("azure.identity") is not None
    except (ImportError, ValueError):
        return False


def app_setup() -> tuple[dict[str, str], list[str]]:
    """The App values, and what stops the App sign-in, by name only.

    The values come from the environment first, then from the credentials
    file (credentials_file). Each problem names a variable, a setting, the
    path of the credentials file or the package. No problem holds a value.
    """
    values = {name: os.environ.get(name, "").strip() for name in APP_VARIABLES}
    problems: list[str] = []
    missing = [name for name in APP_VARIABLES if not values[name]]
    if missing:
        try:
            values.update(read_credentials_file(credentials_file(), missing))
        except CompanyAuthError as exc:
            problems.append(str(exc))
    for name in APP_VARIABLES:
        if not values.get(name):
            problems.append(f"{name} is missing")
    if not gld_settings.get("WB_AUTH_SCOPE"):
        problems.append("WB_AUTH_SCOPE is not set")
    if not azure_identity_installed():
        problems.append(NO_AZURE_IDENTITY)
    return {name: value for name, value in values.items() if value}, problems


def app_problems() -> list[str]:
    """What stops the App sign-in on this machine, or an empty list."""
    return app_setup()[1]


def app_problem_sentence(problems: list[str]) -> str:
    """The one text that stops an App launch. It names each problem."""
    return ("The App sign-in cannot start: " + "; ".join(problems)
            + ". No model call was made. Set the AZURE_ values in the "
            "environment or in the credentials file: "
            f"{default_credentials_file()}, or the file that "
            "WB_CREDENTIALS_FILE names. Codes/readiness/SETUP.md explains "
            "how.")


def _app_token(values: dict[str, str], scope: str) -> object:
    """A token from azure-identity's ClientSecretCredential.

    An azure-identity error can hold the tenant, the client or the scope in
    its text. So the error is named by its class only, and it is not
    chained: no traceback shows its text.
    """
    try:
        from azure.identity import ClientSecretCredential
    except ImportError:
        raise CompanyAuthError(
            NO_AZURE_IDENTITY + ", so no model call was made.") from None
    credential = None
    failure = ""
    token: object = None
    try:
        credential = ClientSecretCredential(
            tenant_id=values["AZURE_TENANT_ID"],
            client_id=values["AZURE_CLIENT_ID"],
            client_secret=values["AZURE_CLIENT_SECRET"])
        token = credential.get_token(scope)
    except Exception as exc:  # noqa: BLE001 - every failure is folded
        failure = type(exc).__name__
    finally:
        close = getattr(credential, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # noqa: BLE001 - a close never stops the run
                pass
    if failure:
        raise CompanyAuthError(
            f"the App sign-in failed ({failure}), so no model call was "
            "made. Check that you are on the World Bank network (App does "
            "not work outside it, even on the VPN), and check the AZURE_ "
            "values and WB_AUTH_SCOPE.")
    return token


def address_problem(url: str) -> str:
    """Why ``url`` is not an allowed gateway address, or "" when it is.

    Allowed: https, no user name or password, and a host that is
    worldbank.org or ends in .worldbank.org. An IP address, plain http,
    another domain and a look-alike domain are refused.
    """
    text = str(url or "")
    if not text:
        return "the gateway address is empty"
    if any(ch.isspace() or ch == "\\" or ord(ch) < 32 for ch in text):
        return "the gateway address holds a space, a backslash or a control character"
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
        parts.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        return "the gateway address cannot be read as a URL"
    if parts.scheme.lower() != "https":
        return "the gateway address does not start with https://"
    if not _PLAIN_NETLOC.match(parts.netloc.lower()):
        return ("the gateway address carries a user name, a password or an "
                "unusual host part")
    if host != BANK_DOMAIN and not host.endswith("." + BANK_DOMAIN):
        return (f"the gateway host {host or '(none)'} is not {BANK_DOMAIN} "
                f"and does not end in .{BANK_DOMAIN}")
    return ""


def gateway_base_url() -> str:
    """The checked gateway address, or GatewayAddressError.

    The check runs before any client is built, so a changed
    MAIFACTORY_BASE_URL can never send a request outside the bank.
    """
    url = gld_settings.get("MAIFACTORY_BASE_URL", DEFAULT_BASE_URL)
    problem = address_problem(url)
    if problem:
        raise GatewayAddressError(
            f"MAIFACTORY_BASE_URL was refused and no model call was made: "
            f"{problem}; it must be an https address on {BANK_DOMAIN} or on "
            f"a host that ends in .{BANK_DOMAIN}.")
    return url


def company_client():
    """An OpenAI-protocol client signed in through the bank.

    Returns a fresh client with a fresh token. Tokens are short-lived, so a
    long chat session that starts getting 401s should simply call this again
    rather than try to refresh anything in place.

    The team name, the address and the sign-in method are checked first,
    before any package is imported and before any sign-in, so a refusal
    costs nothing. The method is the choice of the launch
    (GLD_GATEWAY_SIGN_IN), then WB_AUTH_METHOD, then Desktop. An App
    sign-in with a missing value stops here and names the value.
    """
    team = require_team()
    base_url = gateway_base_url()
    method = sign_in_method()

    values: dict[str, str] = {}
    if method == APP:
        values, problems = app_setup()
        if problems:
            raise CompanyAuthError(app_problem_sentence(problems))
    else:
        try:
            from itsai.platform.authentication import DesktopToken
        except ImportError as exc:
            raise CompanyAuthError(
                "the itsai package is not installed. It is the bank's "
                "internal auth library; install it from the internal index "
                "on a bank machine. The pipeline has no other model route."
            ) from exc
    try:
        from openai import DefaultHttpxClient, OpenAI
    except ImportError as exc:
        raise CompanyAuthError(
            "the openai package is not installed (pip install openai). The "
            "bank gateway speaks the OpenAI protocol, so the client is the "
            "openai SDK even though the model behind it may vary."
        ) from exc

    if method == APP:
        token = _app_token(values, gld_settings.get("WB_AUTH_SCOPE"))
    else:
        auth_env = gld_settings.get("WB_AUTH_ENV", DEFAULT_AUTH_ENV)
        try:
            credential = DesktopToken()
            token = credential.get_token(env=auth_env)
        except Exception as exc:
            # itsai's own exception types cannot be imported off the bank
            # network, so every sign-in failure is folded into the one
            # error the chat knows.
            raise CompanyAuthError(
                f"the bank sign-in failed ({type(exc).__name__}: {exc}). "
                f"Check that you are on the bank network and that "
                f"WB_AUTH_ENV ({auth_env!r}) is an environment DesktopToken "
                f"accepts."
            ) from exc
    # Some versions hand back the raw string, some an object carrying .token.
    token = getattr(token, "token", token)
    # An empty token must stop here. The openai client reads OPENAI_API_KEY
    # from the environment when api_key is None, and a personal key must
    # never stand in for the bank token.
    if not isinstance(token, str) or not token.strip():
        raise CompanyAuthError(
            "the bank sign-in returned no token, so no model call was made.")

    # The SDK follows redirects by default. A redirect from the gateway
    # would send the request body to another host, so the client refuses
    # every redirect and the request fails at the gateway instead.
    client = OpenAI(
        base_url=base_url,
        api_key=token,
        timeout=REQUEST_TIMEOUT_SECONDS,
        http_client=DefaultHttpxClient(follow_redirects=False),
        default_headers={
            "x-source-type": "interactive",
            "x-team-name": team,
        },
    )
    # The client must hold the checked address. A client that took its
    # address from anywhere else is refused before its first request.
    held = getattr(client, "base_url", None)
    if held is not None and address_problem(str(held)):
        raise GatewayAddressError(
            "the model client does not hold the checked gateway address, "
            "so no model call was made.")
    return client


# ---------------------------------------------------------------------------
# one signed-in client for each process
# ---------------------------------------------------------------------------

# CHANGED (2026-10-08, s-start-speed): the age at which the held client of
# the process is no longer given to a new session, in seconds. Owner report,
# 2026-10-08: about 5 minutes passed between the Enter of an [s] message and
# "waiting for the gateway, request 1", and each session signed in again.
# CHANGED (2026-10-08, sign-in 1 hour): 60 minutes in place of 30. Owner,
# 2026-10-08: "The sign-in should be re-used for 1 hour not jsut 30 minutes".
# A 401 before the 60 minutes still makes a new sign-in (``expired``).
CLIENT_REUSE_SECONDS = 60 * 60

# The clock of the client age. A test replaces it.
_now = time.monotonic

# The held client, the time of its sign-in, the settings it was made with,
# and the function that made it. It lives in the memory of this process
# only: no file, no log and no environment variable holds the client or its
# token.
_held: dict = {"client": None, "since": None, "key": None, "maker": None}
_held_lock = threading.Lock()


def _client_key() -> tuple | None:
    """The settings that decide the client, or None when a check fails.

    A failed check (no team name, a refused address, an unknown method)
    gives None. The caller then calls company_client, which raises the same
    error, so the rules of company_client hold for each new session."""
    try:
        return (require_team(), gateway_base_url(), sign_in_method(),
                gld_settings.get("WB_AUTH_ENV", DEFAULT_AUTH_ENV),
                gld_settings.get("WB_AUTH_SCOPE"))
    except CompanyAuthError:
        return None


def shared_client(*, expired: object = None):
    """The signed-in client of this process: the held client while it is
    younger than CLIENT_REUSE_SECONDS, else a new one from company_client.

    ``expired`` is the client of a session that got a 401. When the held
    client is that client, it is dropped and a new sign-in follows. When
    another session already signed in again, its newer client is given.

    The team name, the address and the method are checked at each call,
    before a held client is given. A failed check never gives the held
    client: company_client then raises its own error. A held client counts
    only for the settings it was made with, and only while company_client
    is the function that made it (a test that replaces company_client gets
    a client of its own). The lock makes one sign-in at a time; a second
    session waits for it and then gets the same client.
    """
    key = _client_key()
    with _held_lock:
        if expired is not None and _held["client"] is expired:
            _held.update(client=None, since=None, key=None, maker=None)
        held = _held["client"]
        if (held is not None and key is not None and _held["key"] == key
                and _held["maker"] is company_client
                and _now() - _held["since"] < CLIENT_REUSE_SECONDS):
            return held
        maker = company_client
        client = maker()
        if key is None:
            _held.update(client=None, since=None, key=None, maker=None)
        else:
            _held.update(client=client, since=_now(), key=key, maker=maker)
        return client


def forget_client() -> None:
    """Drop the held client, so the next session signs in again."""
    with _held_lock:
        _held.update(client=None, since=None, key=None, maker=None)
