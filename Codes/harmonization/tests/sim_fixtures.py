"""The dataset writer of the simulator's invented demo survey.

The stata-only rule says no pipeline module writes a .dta from
Python; the dataset writers live in the test fixtures. The simulator
builds an invented scratch survey, so its writer lives here, beside
the other fixture builders it reuses.
"""
from __future__ import annotations

from pathlib import Path


def write_persons(path: Path, frame, labels: dict[str, str]) -> Path:
    """The demo survey's one raw file, with its variable labels."""
    import pyreadstat  # noqa: PLC0415

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(frame, str(path), column_labels=labels)
    return path
