"""Read and filter the derived GLD corpus for review tools."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Iterator


def iter_blocks(corpus_path: Path) -> Iterator[dict[str, Any]]:
    with corpus_path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(f"Invalid JSONL at line {line_number}: {error}") from error


def _matches(actual: Any, expected: str | int | Iterable[str | int] | None) -> bool:
    if expected is None:
        return True
    choices = (expected,) if isinstance(expected, (str, int)) else expected
    accepted = {str(choice).casefold() for choice in choices}
    return str(actual).casefold() in accepted


def _version_number(value: Any) -> int:
    match = re.search(r"\d+", str(value or ""))
    return int(match.group()) if match else -1


def search_blocks(
    corpus_path: Path,
    *,
    name: str | Iterable[str] | None = None,
    country: str | Iterable[str] | None = None,
    year: int | Iterable[int] | None = None,
    survey: str | Iterable[str] | None = None,
    harmonization_version: str | Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Search metadata; 'latest' keeps the highest V-number per survey/source version."""
    matches = []
    for block in iter_blocks(corpus_path):
        if not _matches(block.get("country", ""), country):
            continue
        if not _matches(block.get("year", ""), year):
            continue
        if not _matches(block.get("survey", ""), survey):
            continue
        matches.append(block)

    if harmonization_version is not None and not (
        isinstance(harmonization_version, str)
        and harmonization_version.casefold() == "all"
    ):
        if isinstance(harmonization_version, str) and harmonization_version.casefold() == "latest":
            latest: dict[tuple[str, str, str, str], int] = {}
            for block in matches:
                key = tuple(
                    str(block.get(field, "")).casefold()
                    for field in ("country", "year", "survey", "study_version")
                )
                latest[key] = max(latest.get(key, -1), _version_number(block.get("harmonization_version")))
            matches = [
                block for block in matches
                if _version_number(block.get("harmonization_version"))
                == latest[tuple(
                    str(block.get(field, "")).casefold()
                    for field in ("country", "year", "survey", "study_version")
                )]
            ]
        else:
            matches = [block for block in matches if _matches(block.get("harmonization_version", ""), harmonization_version)]

    return [block for block in matches if _matches(block.get("name", ""), name)]

def available_variable_names(corpus_path: Path) -> list[str]:
    return sorted({block["name"] for block in iter_blocks(corpus_path) if block["segment_type"] == "harmonization_block"})

