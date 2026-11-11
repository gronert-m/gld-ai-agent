"""The GLD folder parser for the tools in Codes/tools.

GLD stores each survey as a container folder named CCC_YYYY_SURVEY that holds a
raw master folder and one or more harmonized folders beside it:

    GEO_2024_LFS/
        GEO_2024_LFS_V01_M/             the raw deposit
        GEO_2024_LFS_V01_M_V01_A_GLD/   a harmonization of that deposit

This module owns the three name patterns and the walk that finds surveys, so
the audit tools give one answer to "which folder is this". Its scope is the
tools in this folder. The readiness pipeline keeps its own, looser rules:
run_readiness.find_work_folder and datacheck.infer_folders accept any folder
whose name ends in _A_GLD, and docreview/intake.py has its own FOLDER_RE.
Real GLD trees use the full form and parse the same under every rule.
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

SURVEY_NAME = re.compile(
    r"^(?P<country>[A-Za-z]{3})_(?P<year>\d{4})_(?P<survey>.+)$"
)
MASTER_NAME = re.compile(r"^(?P<base>.+)_V(?P<master>\d{2})_M$")
HARM_NAME = re.compile(
    r"^(?P<base>.+)_V(?P<master>\d{2})_M_V(?P<harm>\d{2})_A_GLD$"
)


@dataclass(frozen=True)
class SurveyFolder:
    path: Path
    base: str
    country: str
    year: str
    survey: str
    masters: tuple[Path, ...]
    harmonized: tuple[Path, ...]


def discover_surveys(root: Path, max_surveys: int) -> tuple[list[SurveyFolder], bool]:
    """Walk ``root`` and return every survey container found, sorted by name.

    A container counts only when its name parses AND it holds at least one
    master or harmonized child whose base matches the container name. The
    walk does not descend into a recognised container, and it skips hidden
    folders and symlinks, so a symlinked child never becomes a master or a
    harmonized folder.
    """
    surveys: list[SurveyFolder] = []
    truncated = False
    for current, directory_names, _ in os.walk(root, followlinks=False):
        path = Path(current)
        # os.walk lists a symlinked folder even with followlinks=False; it only
        # declines to descend into it. Drop it here so it cannot become a child.
        directory_names[:] = [
            name
            for name in directory_names
            if not name.startswith(".") and not (path / name).is_symlink()
        ]
        match = _container_match(path.name)
        if match is None:
            continue
        masters, harmonized = _gld_children(path, directory_names)
        if not masters and not harmonized:
            continue
        surveys.append(
            SurveyFolder(
                path=path,
                base=path.name,
                country=match.group("country"),
                year=match.group("year"),
                survey=match.group("survey"),
                masters=masters,
                harmonized=harmonized,
            )
        )
        directory_names[:] = []
        if len(surveys) > max_surveys:
            surveys = surveys[:max_surveys]
            truncated = True
            break
    return sorted(surveys, key=lambda survey: survey.base), truncated


def matching_master(harmonized: Path, masters: tuple[Path, ...]) -> Path | None:
    """The raw master a harmonized folder was built from, by version token."""
    match = HARM_NAME.match(harmonized.name)
    if not match:
        return None
    expected = f"{match.group('base')}_V{match.group('master')}_M"
    return next((master for master in masters if master.name == expected), None)


def is_survey_container(path: Path) -> bool:
    """True when ``path`` is a container by the rule discover_surveys applies:
    the name parses and a master or harmonized child carries that name."""
    if _container_match(path.name) is None:
        return False
    try:
        names = [
            child.name
            for child in path.iterdir()
            if child.is_dir() and not child.is_symlink()
        ]
    except OSError:
        return False
    masters, harmonized = _gld_children(path, names)
    return bool(masters or harmonized)


def survey_context(path: Path) -> str | None:
    """The survey container name a file sits under, or None.

    A misnamed child such as CCC_YYYY_SURVEY_V01_M_A_GLD parses as a survey
    name, so the container test decides, not the name alone.
    """
    for parent in path.parents:
        if is_survey_container(parent):
            return parent.name
    return None


def unrecognised_children(survey: SurveyFolder) -> list[Path]:
    """Container children that look like GLD folders but fail the name rule.

    The audit names these so a survey stored as ``_V01_M_A_GLD`` is reported
    as misnamed instead of silently skipped.
    """
    known = set(survey.masters) | set(survey.harmonized)
    try:
        children = sorted(
            child
            for child in survey.path.iterdir()
            if child.is_dir() and not child.is_symlink()
        )
    except OSError:
        return []
    return [
        child
        for child in children
        if child not in known
        and child.name.startswith(survey.base + "_")
        and child.name.endswith(("_M", "_A_GLD"))
    ]


def _container_match(name: str) -> re.Match[str] | None:
    match = SURVEY_NAME.match(name)
    if not match or MASTER_NAME.match(name) or HARM_NAME.match(name):
        return None
    return match


def _gld_children(
    container: Path, names: Iterable[str]
) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    names = list(names)
    masters = tuple(
        sorted(
            container / name
            for name in names
            if (parsed := MASTER_NAME.match(name))
            and parsed.group("base") == container.name
        )
    )
    harmonized = tuple(
        sorted(
            container / name
            for name in names
            if (parsed := HARM_NAME.match(name))
            and parsed.group("base") == container.name
        )
    )
    return masters, harmonized
