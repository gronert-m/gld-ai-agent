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


@pytest.fixture(autouse=True, scope="session")
def _the_long_screens_for_the_earlier_tests():
    """CHANGED (2026-10-02, screens build): harmonization-readiness and
    harmonization-prep print the vertical screen by default now. Owner,
    2026-10-02: "can we please make it minialist sure, but it has to eb
    organized and colored... i like how we organized the harmonization
    console, maybe we can align". The long screens stay behind
    GLD_SCREEN=long, and the tests written for them keep running on them,
    with their assertions unchanged. The tests of the vertical screen
    (test_screen_blocks.py and the files beside it) clear GLD_SCREEN
    themselves."""
    held = os.environ.get("GLD_SCREEN")
    os.environ["GLD_SCREEN"] = "long"
    try:
        yield
    finally:
        if held is None:
            os.environ.pop("GLD_SCREEN", None)
        else:
            os.environ["GLD_SCREEN"] = held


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
