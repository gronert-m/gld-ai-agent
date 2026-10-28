"""Helpers for the tests of the panel flags of the chat tools.

Added 2026-10-27 (check audit). The chat tools refused a place by the
archive rule, a folder outside the GLD structure and a change with no
metadata folder. They show the same sentences as a flag in the panel now,
ask "Are you sure you want to proceed?", and act on a typed yes. The
owner's rule of 2026-10-01: flag a file operation, and do not restrict it.
A test that asserted a refusal now answers no, and it asserts the flag in
the panel and that nothing changed.
"""
from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from typing import Iterator
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import survey_tools  # noqa: E402

DECLINED = "the person at the keyboard did not confirm; nothing changed."
SURE = "Are you sure you want to proceed?"


def flag_of(refusal: str) -> str:
    """The panel flag that took the place of a refusal of the archive rule."""
    said = refusal[len("refusing: "):] if refusal.startswith("refusing: ") \
        else refusal
    said = said.replace(" Nothing changed.", "").strip()
    said = said.replace(survey_tools.NO_TOP_ARCHIVE,
                        survey_tools.NEW_TOP_ARCHIVE_FLAG)
    return said[:1].upper() + said[1:]


def no(prompt: str = "") -> str:
    """The answer no to a question of a tool."""
    return "no"


@contextlib.contextmanager
def panel_lines() -> Iterator[list[str]]:
    """Every line of every confirm panel of the tools in the block."""
    lines: list[str] = []
    with mock.patch.object(survey_tools.ui, "confirm_panel",
                           side_effect=lambda title, shown:
                           lines.extend(shown)):
        yield lines
