from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

from .results import Issue, issue

FOLDER_RE = re.compile(r"^(?P<country>[A-Za-z]{3})_(?P<year>\d{4})_(?P<survey>.+?)_V(?P<vermast>\d+)_M_V(?P<veralt>\d+)_A_GLD$", re.IGNORECASE)


def _scalar(df: pd.DataFrame, column: str) -> Any:
    if column not in df.columns:
        return None
    values = df[column].dropna().astype(str).str.strip().unique()
    return values[0] if len(values) == 1 else None


def _version(value: Any) -> int | None:
    if value is None:
        return None
    match = re.search(r"(\d+)", str(value))
    return int(match.group(1)) if match else None


def run_identity_checks(df: pd.DataFrame, survey_root: Path, data_file: Path) -> list[Issue]:
    issues: list[Issue] = []
    match = FOLDER_RE.match(survey_root.name)
    if not match:
        return [issue("2. Survey & ID", "survey_identity_agreement", "folder", "error", "Survey folder does not follow CCC_YYYY_Survey_V##_M_V##_A_GLD", observed=survey_root.name, expected=FOLDER_RE.pattern)]

    expected = match.groupdict()
    comparisons = {
        "countrycode": (expected["country"].upper(), _scalar(df, "countrycode")),
        "year": (int(expected["year"]), _version(_scalar(df, "year"))),
        "survname": (expected["survey"], _scalar(df, "survname") or _scalar(df, "survey")),
        "vermast": (int(expected["vermast"]), _version(_scalar(df, "vermast"))),
        "veralt": (int(expected["veralt"]), _version(_scalar(df, "veralt"))),
    }
    for variable, (folder_value, data_value) in comparisons.items():
        normalized_data = str(data_value).upper() if data_value is not None else None
        normalized_folder = str(folder_value).upper()
        if normalized_data is None or normalized_data != normalized_folder:
            issues.append(issue("2. Survey & ID", "survey_identity_agreement", variable, "error", "Embedded survey identity does not agree with the survey folder", observed=data_value, expected=folder_value))

    stem = data_file.stem
    accepted_prefixes = {survey_root.name.lower(), f"{expected['country']}_{expected['year']}_{expected['survey']}".lower()}
    if not any(stem.lower().startswith(prefix) for prefix in accepted_prefixes):
        issues.append(issue("2. Survey & ID", "survey_identity_agreement", "filename", "error", "Harmonized filename does not agree with the survey folder", observed=data_file.name, expected=f"prefix {survey_root.name}"))
    return issues
