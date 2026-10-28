"""The sign-in question of a launch: App or Desktop.

harmonization-readiness, harmonization-prep and harmonization ask it once
per launch, before any model step, when the launch can make a model call.
The owner, 2026-10-01: "it should ask everytime we launch the
harmonization-readiness or prep or harmonization".

The answer goes into GLD_GATEWAY_SIGN_IN (wb_auth.SIGN_IN_ENV). This
process and every child process it starts (the readiness chat, doc-review,
the prep agent, the planning agent) read it in wb_auth.company_client, so
a child never asks again.

The order of the answers:

  1. --sign-in app or --sign-in desktop answers with no prompt.
  2. A value in GLD_GATEWAY_SIGN_IN is the answer of the launch that
     started this process. It is used with no prompt.
  3. A person at the keyboard gets the warning and the question. Enter
     takes WB_AUTH_METHOD from the settings (Desktop when it is not set).
  4. No person at the keyboard (the input is not a terminal, or it ends):
     WB_AUTH_METHOD from the settings, Desktop when it is not set. One line
     says which method and why. Nothing waits for an answer.

An App answer is checked at once. A missing AZURE_ value, a missing
WB_AUTH_SCOPE, an unreadable credentials file or a missing azure-identity
package gives a stop text before any paid step. The text names each one and
never shows a value. CHANGED (2026-10-27, check audit): harmonization-
readiness ended on that text. It now shows the text as a flag with
SKIP_MODEL_STEPS, makes no model call, and runs the free steps. Without a
sign-in, no model call happens anyway. The owner: "checks flag, never
block". The caller decides what a stop text does: settle itself does not
change.

A credentials file inside a git folder or a OneDrive folder gets one
warning line (wb_auth.credentials_warning), and the launch goes on. The
question shows it after the network warning and before the question. A
launch with no question shows it when the answer is App. A child process
does not repeat it.
"""
from __future__ import annotations

import os
import sys
from typing import Callable

import gld_settings
import wb_auth

WARNING = ("App works only on the World Bank network. It does not work "
           "outside the World Bank network, even on the VPN.")
QUESTION = ("This run will use model tokens. Choose the sign-in to the "
            "gateway: [a] App or [d] Desktop.")
# The values of --sign-in.
CHOICES = (wb_auth.APP, wb_auth.DESKTOP)
# A person who types something other than a or d three times gets no
# fourth prompt. The launch stops and makes no model call.
MAX_TRIES = 3
NO_ANSWER = ("The sign-in question got no a or d, so no model call was "
             "made.")
# The sentence after a stop text of settle, when the launch goes on with
# its free steps. Added 2026-10-27 (check audit).
SKIP_MODEL_STEPS = ("The run skips the model steps and runs the free "
                    "steps.")
# The short reason of a skipped model step after such a stop.
NOT_SIGNED_IN = "the gateway sign-in is not complete"


def add_flag(parser) -> None:
    """Add --sign-in to a launch command's parser."""
    parser.add_argument(
        "--sign-in", dest="sign_in", choices=CHOICES, default=None,
        help="answer the sign-in question with no prompt: app (client "
             "credentials; World Bank network only, not on the VPN) or "
             "desktop (the bank's desktop sign-in)")


def model_route() -> bool:
    """Whether a model call is possible at all: the team name is set."""
    return bool(wb_auth.team_name())


def chosen() -> str:
    """The answer of the launch that started this process, or ""."""
    return wb_auth.normal_method(os.environ.get(wb_auth.SIGN_IN_ENV, ""))


def has_keyboard() -> bool:
    """Whether a person can type an answer: the input is a terminal."""
    try:
        stream = sys.stdin
        return bool(stream is not None and stream.isatty())
    except (AttributeError, OSError, ValueError):
        return False


def _name(method: str) -> str:
    return wb_auth.METHOD_NAMES[method]


def _ask(default: str, ask: Callable, say: Callable) -> str | None:
    """The question. Returns the method, None when the input ends, or ""
    after MAX_TRIES answers that are not a or d."""
    say(WARNING)
    place = wb_auth.credentials_warning()
    if place:
        say(place)
    say(QUESTION)
    prompt = f"Type a or d. Enter keeps {_name(default)}: "
    for _ in range(MAX_TRIES):
        try:
            answer = ask(prompt)
        except (EOFError, OSError):
            answer = None
        if answer is None:
            say("")
            return None
        text = str(answer).strip()
        if not text:
            return default
        method = wb_auth.normal_method(text)
        if method:
            return method
        say("Type a for App or d for Desktop.")
    return ""


def settle(flag: str | None = None, *, ask: Callable | None = None,
           say: Callable | None = None,
           keyboard: bool | None = None) -> tuple[str, str]:
    """Settle the sign-in of this launch and put it in GLD_GATEWAY_SIGN_IN.

    Returns (method, stop). ``stop`` is "" when the launch may go on, or the
    text that stops it before any paid step. The variable is set only when
    the launch may go on. ``ask`` reads one answer (``input`` by default)
    and ``say`` prints one line (``print`` by default). ``keyboard`` says
    whether a person can answer; by default, whether the input is a
    terminal.
    """
    ask = ask or input
    say = say or print
    # Whether the place of the credentials file was already said: by the
    # question, or by the launch that started this process.
    placed = False
    if flag:
        method = wb_auth.normal_method(flag)
        if not method:
            return "", f"--sign-in must be app or desktop. {NO_ANSWER}"
        say(f"Gateway sign-in: {_name(method)} (--sign-in {method}).")
    else:
        method = chosen()
        if method:
            say(f"Gateway sign-in: {_name(method)}, as chosen at the start "
                "of this run.")
            placed = True
        else:
            try:
                default = wb_auth.configured_method()
            except wb_auth.CompanyAuthError as exc:
                return "", str(exc)
            if keyboard is None:
                keyboard = has_keyboard()
            answer = _ask(default, ask, say) if keyboard else None
            placed = bool(keyboard)
            if answer == "":
                return "", NO_ANSWER
            method = answer or default
            if answer is None:
                why = ("from WB_AUTH_METHOD in the settings"
                       if gld_settings.get("WB_AUTH_METHOD")
                       else "the default, because WB_AUTH_METHOD is not set")
                say(f"No person is at the keyboard, so the gateway sign-in "
                    f"is {_name(method)}, {why}.")
    if method == wb_auth.APP:
        place = "" if placed else wb_auth.credentials_warning()
        if place:
            say(place)
        problems = wb_auth.app_problems()
        if problems:
            return method, wb_auth.app_problem_sentence(problems)
    os.environ[wb_auth.SIGN_IN_ENV] = method
    return method, ""
