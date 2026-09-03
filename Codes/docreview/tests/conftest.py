"""Keep this suite away from the operator's own files.

gateway_adapter records every model call in the daily token ledger, which
falls back to the user's home folder when nothing redirects it. A test that
exercises that path writes a fake call into a real ledger, so the redirect
belongs here rather than in each test that might reach it.

pytest loads this automatically.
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
