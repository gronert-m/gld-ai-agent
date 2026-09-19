"""World Bank model access, the only model route this pipeline has.

The bank's gateway (maifactory) speaks the OpenAI protocol behind Azure API
Management, and authenticates with a short-lived token from the internal
``itsai`` package instead of a personal API key. This module owns that setup
and nothing else, so no other file needs to know how the bank signs a request.

Four rules:

  * One route. A model call goes to the bank gateway or nowhere. There is no
    personal-key route, and no code here reads a personal API key.
  * No secret in code, in argv, or in a log. The token is fetched at runtime
    by ``DesktopToken`` (which runs the bank's own sign-in) and goes straight
    into the client.
  * The address is checked before a client exists. The gateway address must
    be https on worldbank.org or on a host that ends in .worldbank.org. The
    client gets the address and the token explicitly, so OPENAI_BASE_URL and
    OPENAI_API_KEY in the environment change nothing.
  * ``itsai`` and ``openai`` are imported lazily. The module imports fine on a
    machine without them (a laptop at home, CI), and only ``company_client``
    needs them installed.

Environment variables:

  WB_TEAM_NAME          required - the team name the gateway bills to
  WB_AUTH_ENV           default "DEV_DESKTOP" - the DesktopToken environment
  MAIFACTORY_BASE_URL   default the DEV gateway URL below. Must be https on
                        worldbank.org or a host that ends in .worldbank.org
  MAIFACTORY_MODEL      default "gpt-5.6-sol" - confirm with the platform team
                        that the gateway serves this name
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

import gld_settings

DEFAULT_BASE_URL = "https://azapimdev.worldbank.org/maifactory/openai/"
DEFAULT_AUTH_ENV = "DEV_DESKTOP"
DEFAULT_MODEL = "gpt-5.6-sol"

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
    """The team name from the environment or the settings file, or ""."""
    return gld_settings.get("WB_TEAM_NAME")


def require_team() -> str:
    """The team name, or CompanyAuthError with NO_TEAM_SENTENCE."""
    team = team_name()
    if not team:
        raise CompanyAuthError(NO_TEAM_SENTENCE)
    return team


def company_model() -> str:
    return gld_settings.get("MAIFACTORY_MODEL", DEFAULT_MODEL)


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

    The team name and the address are checked first, before any package is
    imported and before any sign-in, so a refusal costs nothing.
    """
    team = require_team()
    base_url = gateway_base_url()

    try:
        from itsai.platform.authentication import DesktopToken
    except ImportError as exc:
        raise CompanyAuthError(
            "the itsai package is not installed. It is the bank's internal "
            "auth library; install it from the internal index on a bank "
            "machine. The pipeline has no other model route."
        ) from exc
    try:
        from openai import DefaultHttpxClient, OpenAI
    except ImportError as exc:
        raise CompanyAuthError(
            "the openai package is not installed (pip install openai). The "
            "bank gateway speaks the OpenAI protocol, so the client is the "
            "openai SDK even though the model behind it may vary."
        ) from exc

    auth_env = gld_settings.get("WB_AUTH_ENV", DEFAULT_AUTH_ENV)
    try:
        credential = DesktopToken()
        token = credential.get_token(env=auth_env)
    except Exception as exc:
        # itsai's own exception types cannot be imported off the bank network,
        # so every sign-in failure is folded into the one error the chat knows.
        raise CompanyAuthError(
            f"the bank sign-in failed ({type(exc).__name__}: {exc}). Check "
            f"that you are on the bank network and that WB_AUTH_ENV "
            f"({auth_env!r}) is an environment DesktopToken accepts."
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
