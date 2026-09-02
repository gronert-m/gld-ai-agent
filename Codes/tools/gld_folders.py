"""The canonical GLD folder parser, shared by every tool that walks a GFFS tree.

GLD stores each survey as a container folder named CCC_YYYY_SURVEY that holds a
raw master folder and one or more harmonized folders beside it:

    GEO_2024_LFS/
        GEO_2024_LFS_V01_M/             the raw deposit
        GEO_2024_LFS_V01_M_V01_A_GLD/   a harmonization of that deposit

This module owns the three name patterns and the walk that finds surveys. It
exists so that the audit tools, the readiness pipeline, and any future tool
agree on one answer to "which folder is this", instead of each carrying a
looser copy of the rule.
"""
from __future__ import annotations

import os
import re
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
    folders and symlinks.
    """
    surveys: list[SurveyFolder] = []
    truncated = False
    for current, directory_names, _ in os.walk(root, followlinks=False):
        directory_names[:] = [name for name in directory_names if not name.startswith(".")]
        path = Path(current)
        match = SURVEY_NAME.match(path.name)
        if not match or MASTER_NAME.match(path.name) or HARM_NAME.match(path.name):
            continue
        children = [path / name for name in directory_names]
        masters = tuple(
            sorted(
                child
                for child in children
                if (parsed := MASTER_NAME.match(child.name))
                and parsed.group("base") == path.name
            )
        )
        harmonized = tuple(
            sorted(
                child
                for child in children
                if (parsed := HARM_NAME.match(child.name))
                and parsed.group("base") == path.name
            )
        )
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


def survey_context(path: Path) -> str | None:
    """The survey container name a file sits under, or None."""
    for parent in path.parents:
        if (
            SURVEY_NAME.match(parent.name)
            and not MASTER_NAME.match(parent.name)
            and not HARM_NAME.match(parent.name)
        ):
            return parent.name
    return None
