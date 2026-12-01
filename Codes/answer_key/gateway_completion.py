"""The chat callable of the answer key: one request to mAI Factory, the reply text back.

The SVIS harness (survey_scribe.harness, run-gateway) loads this file with
--completion <this file>:make_completion. It calls make_completion() with no
argument and gets a callable. The harness calls that callable with the keyword
arguments of one OpenAI-protocol chat request (messages and, in some modes,
response_format) and writes the reply text to the answer file.

The sign-in, the address check, the team name and the model name come from
GLD's own wb_auth (Codes/readiness/wb_auth.py), like the Survey Scribe runner
of the survey-scribe-test branch (MaiFactoryProvider, BankToken):

* company_client() makes a client with a fresh bank token, the checked
  gateway address and the headers x-source-type and x-team-name.
* A token is short-lived. The callable gets a new client after 20 minutes,
  and again after an authentication error.
* The model is always company_model(). The harness names its own models in
  the tasks, but the gateway serves only its own names.

A rate limit, a lost connection, a time-out or a server error gets three more
tries with a pause. Any other error goes back to the harness. The harness then
tries its next mode (no page images, or json_object instead of a strict JSON
schema) and records the change in exchange/gateway.json.
"""
from __future__ import annotations

import importlib
import sys
import time
from pathlib import Path

READINESS = Path(__file__).resolve().parents[1] / "readiness"
TOKEN_AGE_SECONDS = 20 * 60
REQUEST_TIMEOUT_SECONDS = 15 * 60
PAUSES = (5, 20, 60)
# The openai exception names that mean "try again later". A refusal of the
# request itself (BadRequestError) is not on the list: the harness must see it
# at once, so that it can change the mode.
TRANSIENT = frozenset({"RateLimitError", "APIConnectionError",
                       "APITimeoutError", "InternalServerError"})


def load_wb_auth():
    """Import wb_auth from Codes/readiness of this repository."""
    if str(READINESS) not in sys.path:
        sys.path.insert(0, str(READINESS))
    return importlib.import_module("wb_auth")


class _Client:
    """The current bank client. A new one comes after TOKEN_AGE_SECONDS."""

    def __init__(self, wb_auth, clock) -> None:
        self._wb_auth = wb_auth
        self._clock = clock
        self._client = None
        self._time = 0.0

    def get(self):
        if self._client is None or self._clock() - self._time > TOKEN_AGE_SECONDS:
            self.renew()
        return self._client

    def renew(self) -> None:
        client = self._wb_auth.company_client()
        self._client = client.with_options(timeout=REQUEST_TIMEOUT_SECONDS) \
            if hasattr(client, "with_options") else client
        self._time = self._clock()


def make_completion(wb_auth=None, sleep=time.sleep, clock=time.monotonic):
    """Return the chat callable. The harness calls this with no argument.

    The checks of wb_auth (the team name and the gateway address) run here,
    before the first request, so a missing setting stops the run at once.
    """
    auth = wb_auth if wb_auth is not None else load_wb_auth()
    auth.require_team()
    auth.gateway_base_url()
    model = auth.company_model()
    holder = _Client(auth, clock)

    def completion(**kwargs) -> str:
        request = dict(kwargs)
        request["model"] = model
        for attempt in range(len(PAUSES) + 1):
            client = holder.get()
            try:
                response = client.chat.completions.create(**request)
            except Exception as error:  # noqa: BLE001 - sorted by its name below
                kind = type(error).__name__
                last = attempt == len(PAUSES)
                if kind == "AuthenticationError" and not last:
                    holder.renew()
                    continue
                if kind in TRANSIENT and not last:
                    sleep(PAUSES[attempt])
                    continue
                raise
            choices = getattr(response, "choices", None) or []
            if not choices:
                raise RuntimeError("the gateway reply holds no choice")
            return choices[0].message.content or ""
        raise RuntimeError("the gateway gave no reply")  # not reached

    return completion
