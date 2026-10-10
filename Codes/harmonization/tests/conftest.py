"""Give every harmonization test a console that takes VT processing.

Added (2026-10-10, kb-c7-windows). theme.enable_vt() asks the console of
the real stdout for VT processing (the color codes). On macOS and Linux it
returns True. On Windows it returns False when stdout is a pipe. The C7
step of the knowledge-base chain and the mailbox send stdout to a pipe. So
in K4 run 6 on the owner's Windows laptop (request
20261010-083256-kb-dry-run), plan_page.Screen, progress.LiveBlock and
child_screen.Screen stayed plain, and every test that asks for the styled
form with a terminal stream got the plain page. These files failed there:
test_run_plan_page.py (2 failed), test_plan_page.py (15 failed, with the
failed subtests), test_lstatus_snapshot.py (4 failed, with the failed
subtests) and test_card_talk_followups.py (5 failed). On the Mac, a plugin
that makes enable_vt return False makes 2, 5, 1 and 4 tests of these files
fail, and they pass with this fixture.

The fixture makes theme.enable_vt return True for each test, as it does on
macOS and Linux, so it changes nothing on the Mac. It patches the module
object that plan_page, progress and child_screen use (sys.modules["theme"]).
A test that patches enable_vt itself still decides, because its patch comes
after the fixture (test_route_table_and_code.py does this to check the plain
form of a console that refuses VT processing). The terminal check
(theme.stream_wants) is not changed: a stream that is not a terminal still
gets the plain form. The tests set GLD_GLYPHS=unicode for the glyph
difference of Windows.

pytest loads this file. A test module that runs directly with unittest does
not get it.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

READINESS = Path(__file__).resolve().parents[2] / "readiness"


def _theme():
    """The theme module that plan_page, progress and child_screen use.

    Codes/readiness goes on sys.path only for the import, so the import
    order of the tests does not change."""
    held = sys.modules.get("theme")
    if held is not None:
        return held
    folder = str(READINESS)
    added = folder not in sys.path
    if added:
        sys.path.insert(0, folder)
    try:
        return importlib.import_module("theme")
    finally:
        if added:
            sys.path.remove(folder)


@pytest.fixture(autouse=True)
def _a_console_that_takes_vt(monkeypatch):
    monkeypatch.setattr(_theme(), "enable_vt", lambda: True)
