"""World Bank model access for the readiness chat.

The bank's gateway (maifactory) speaks the OpenAI protocol behind Azure API
Management, and authenticates with a short-lived token from the internal
``itsai`` package instead of a personal API key. This module owns that setup
and nothing else, so no other file needs to know how the bank signs a request.

Three rules:

  * No secret in code, in argv, or in a log. The token is fetched at runtime
    by ``DesktopToken`` (which runs the bank's own sign-in) and goes straight
    into the client.
  * Everything an operator may vary is an environment variable, so the same
    code runs in DEV today and PROD later without an edit.
  * ``itsai`` and ``openai`` are imported lazily. The module imports fine on a
    machine without them (a laptop at home, CI), and only ``company_client``
    needs them installed.

Environment variables:

  WB_TEAM_NAME          required - the team name the gateway bills to
  WB_AUTH_ENV           default "DEV_DESKTOP" - the DesktopToken environment
  MAIFACTORY_BASE_URL   default the DEV gateway URL below
  MAIFACTORY_MODEL      default "gpt-5.6-sol" - confirm with the platform team
                        that the gateway serves this name
"""
from __future__ import annotations

import os

import gld_settings

DEFAULT_BASE_URL = "https://azapimdev.worldbank.org/maifactory/openai/"
DEFAULT_AUTH_ENV = "DEV_DESKTOP"
DEFAULT_MODEL = "gpt-5.6-sol"


class CompanyAuthError(RuntimeError):
    """Company access could not be set up. The message says what to fix."""


def company_model() -> str:
    return gld_settings.get("MAIFACTORY_MODEL", DEFAULT_MODEL)


def company_client():
    """An OpenAI-protocol client signed in through the bank.

    Returns a fresh client with a fresh token. Tokens are short-lived, so a
    long chat session that starts getting 401s should simply call this again
    rather than try to refresh anything in place.
    """
    team = gld_settings.get("WB_TEAM_NAME")
    if not team:
        raise CompanyAuthError(
            "no team name is set. The gateway requires one on every request. "
            "Run the setup once (harmonization-readiness --configure), or "
            "set the WB_TEAM_NAME environment variable."
        )

    try:
        from itsai.platform.authentication import DesktopToken
    except ImportError as exc:
        raise CompanyAuthError(
            "the itsai package is not installed. It is the bank's internal "
            "auth library; install it from the internal index on a bank "
            "machine. On a machine without it, run with --provider anthropic."
        ) from exc
    try:
        from openai import OpenAI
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

    return OpenAI(
        base_url=gld_settings.get("MAIFACTORY_BASE_URL", DEFAULT_BASE_URL),
        api_key=token,
        default_headers={
            "x-source-type": "interactive",
            "x-team-name": team,
        },
    )
