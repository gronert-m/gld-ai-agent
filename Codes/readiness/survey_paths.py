"""Resolve the raw dataset folder consistently for preparation and chat."""
from __future__ import annotations

import re
from pathlib import Path

# A master folder is CCC_YYYY_Survey_V##_M and a harmonized one adds
# _V##_A_GLD. The pattern mirrors _MASTER_OR_HARMONIZED in survey_tools.py;
# keep the two the same. It lives here too because this module must stay
# dependency-free for the scripts that import it alone.
_MASTER_OR_HARMONIZED = re.compile(
    r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")


def survey_folder_of(path: Path | str) -> Path:
    """The survey folder for a path a caller handed over as the survey.

    A survey folder holds the master folder and possibly the harmonized
    one. When the given path IS one of those, by its own name, the caller
    is one level too deep and the parent is the survey folder. The name
    must match the whole pattern; a name that merely contains _M is left
    alone. A path whose name does not match is returned unchanged.
    """
    given = Path(path)
    if _MASTER_OR_HARMONIZED.fullmatch(given.name):
        return given.parent
    return given


def find_stata_dir(survey_root: Path | str) -> Path | None:
    """Find the first populated Data/Stata under a raw folder or container.

    Keep the pipeline's sorted selection when several raw folders exist.
    A candidate and its datasets must resolve inside the survey: readers
    consume the entire selected directory, so an external link cannot be
    treated as another survey dataset.
    """
    from short_paths import resolved as _plain_resolve
    root = Path(survey_root)
    # One spelling on both sides: a long path resolves with the Windows
    # \\?\ prefix and the survey root without it.
    resolved_root = _plain_resolve(root)
    for candidate in sorted(root.rglob("Data/Stata")):
        if not candidate.is_dir():
            continue
        resolved = _plain_resolve(candidate)
        if not resolved.is_relative_to(resolved_root):
            continue
        datasets = [path for path in candidate.glob("*.dta") if path.is_file()]
        if datasets and all(_plain_resolve(path).is_relative_to(resolved_root)
                            for path in datasets):
            return candidate
    return None
