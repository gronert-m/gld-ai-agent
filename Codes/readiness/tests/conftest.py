"""Keep every test in this folder away from the operator's own files.

Three of these modules exercise code that writes into the user's home: the
settings file, the daily token ledger, and the shell profile the PATH
shortcut appends to. A test that forgets to redirect one of them writes a
fake model call into a real ledger, or a team name into a real config.

Rather than trusting every future test to remember, this redirects the two
environment variables the tooling reads before any test runs, so the default
for the whole folder is a temporary directory. A test that wants to check the
real fallback can still override them itself.

pytest loads this automatically. A module run directly with unittest does not
get it, which is why the tests that write also redirect explicitly.
"""
from __future__ import annotations

import os
import tempfile

import pytest


@pytest.fixture(autouse=True, scope="session")
def _keep_out_of_the_real_home():
    with tempfile.TemporaryDirectory() as tmp:
        previous = {
            name: os.environ.get(name)
            for name in ("GLD_USAGE_LEDGER", "GLD_READINESS_CONFIG")
        }
        os.environ["GLD_USAGE_LEDGER"] = os.path.join(tmp, "usage_ledger.json")
        os.environ["GLD_READINESS_CONFIG"] = os.path.join(tmp, "config.json")
        try:
            yield
        finally:
            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


@pytest.fixture(autouse=True)
def _no_sign_in_from_another_test():
    """A launch puts its sign-in answer in GLD_GATEWAY_SIGN_IN for its
    children (gateway_sign_in.py). A launch inside one test must not
    answer for the next test, so each test starts and ends without it."""
    held = os.environ.pop("GLD_GATEWAY_SIGN_IN", None)
    try:
        yield
    finally:
        os.environ.pop("GLD_GATEWAY_SIGN_IN", None)
        if held is not None:
            os.environ["GLD_GATEWAY_SIGN_IN"] = held
