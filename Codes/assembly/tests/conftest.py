"""The tests of this folder that run harmonization-prep by hand.

CHANGED (2026-10-02, screens build): harmonization-prep prints the
vertical screen by default now. Owner, 2026-10-02: "can we please make it
minialist sure, but it has to eb organized and colored... i like how we
organized the harmonization console, maybe we can align". The long
screens stay behind GLD_SCREEN=long, and the tests of this folder that
run prep by hand were written for them, so they keep running on them with
their assertions unchanged. The tests of the vertical screen are in
Codes/readiness/tests (test_prep_blocks.py).
"""
from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True, scope="session")
def _the_long_screens_for_these_tests():
    held = os.environ.get("GLD_SCREEN")
    os.environ["GLD_SCREEN"] = "long"
    try:
        yield
    finally:
        if held is None:
            os.environ.pop("GLD_SCREEN", None)
        else:
            os.environ["GLD_SCREEN"] = held
