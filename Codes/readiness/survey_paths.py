"""Resolve the raw dataset folder consistently for preparation and chat."""
from __future__ import annotations

from pathlib import Path


def find_stata_dir(survey_root: Path | str) -> Path | None:
    """Find the first populated Data/Stata under a raw folder or container.

    Keep the pipeline's sorted selection when several raw folders exist.
    A candidate and its datasets must resolve inside the survey: readers
    consume the entire selected directory, so an external link cannot be
    treated as another survey dataset.
    """
    root = Path(survey_root)
    resolved_root = root.resolve()
    for candidate in sorted(root.rglob("Data/Stata")):
        if not candidate.is_dir():
            continue
        resolved = candidate.resolve()
        if not resolved.is_relative_to(resolved_root):
            continue
        datasets = [path for path in candidate.glob("*.dta") if path.is_file()]
        if datasets and all(path.resolve().is_relative_to(resolved_root)
                            for path in datasets):
            return candidate
    return None
