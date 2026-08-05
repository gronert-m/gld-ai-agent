from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


SUPPORTED_SUFFIXES = {".dta", ".csv", ".parquet", ".feather"}
SERIES_FOLDER_RE = re.compile(r"^(?P<country>[A-Z]{3})_(?P<year>\d{4})_(?P<survey>.+)$")
GLD_FOLDER_RE = re.compile(
    r"^(?P<country>[A-Z]{3})_(?P<year>\d{4})_(?P<survey>.+)_V(?P<vermast>\d+)_M_V(?P<veralt>\d+)_A_GLD$",
)


@dataclass(frozen=True)
class SeriesIdentity:
    countrycode: str
    current_year: int
    survey_name: str
    current_gld_root: Path
    series_root: Path

    @property
    def prefix(self) -> str:
        return f"{self.countrycode}_{self.current_year}_{self.survey_name}"


def parse_identity(current_gld_root: str | Path, series_root: str | Path | None = None) -> SeriesIdentity:
    current = Path(current_gld_root).resolve()
    if not current.is_dir():
        raise FileNotFoundError(f"Current GLD root does not exist: {current}")
    match = GLD_FOLDER_RE.fullmatch(current.name)
    if not match:
        raise ValueError(
            "Current GLD root must match CCC_YYYY_SurveyName_V##_M_V##_A_GLD: "
            f"{current.name}"
        )
    country = match.group("country").upper()
    year = int(match.group("year"))
    survey = match.group("survey")
    expected_parent = f"{country}_{year}_{survey}"
    if current.parent.name != expected_parent:
        raise ValueError(
            f"Current GLD root must be inside its exact series wave folder {expected_parent}; "
            f"found parent {current.parent.name}."
        )
    root = Path(series_root).resolve() if series_root else current.parent.parent.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Series root does not exist: {root}")
    return SeriesIdentity(country, year, survey, current, root)


def require_step5_approval(identity: SeriesIdentity, explicit_summary: str | Path | None = None) -> Path:
    if explicit_summary:
        candidates = [Path(explicit_summary).resolve()]
    else:
        folder = identity.current_gld_root / "Work" / "5 - Single Year Validation"
        candidates = sorted(folder.glob("*_Summary.json")) if folder.is_dir() else []
    if len(candidates) != 1 or not candidates[0].is_file():
        raise ValueError(
            "Expected exactly one Step 5 Summary.json for the current GLD root; "
            f"found {len(candidates)}."
        )
    payload = json.loads(candidates[0].read_text(encoding="utf-8"))
    if payload.get("advance_to_step_6") is not True:
        raise ValueError("Step 5 has not approved advancement to Step 6.")
    return candidates[0]


def _canonical_gld_folder(wave_folder: Path, identity: SeriesIdentity, year: int) -> tuple[Path, int, int]:
    if year == identity.current_year:
        match = GLD_FOLDER_RE.fullmatch(identity.current_gld_root.name)
        if match is None or identity.current_gld_root.parent != wave_folder:
            raise ValueError("The supplied current GLD root does not belong to the current exact wave folder.")
        return identity.current_gld_root, int(match.group("vermast")), int(match.group("veralt"))
    matches: list[tuple[int, int, Path]] = []
    for child in wave_folder.iterdir():
        if not child.is_dir():
            continue
        match = GLD_FOLDER_RE.fullmatch(child.name)
        if not match:
            continue
        if (
            match.group("country").upper() == identity.countrycode
            and int(match.group("year")) == year
            and match.group("survey") == identity.survey_name
        ):
            matches.append((int(match.group("vermast")), int(match.group("veralt")), child))
    if not matches:
        raise FileNotFoundError(f"No matching *_A_GLD version folder in {wave_folder}")
    vermast, veralt, selected = max(matches, key=lambda item: (item[0], item[1]))
    return selected, vermast, veralt


def find_harmonized_file(gld_root: Path) -> Path:
    harmonized = gld_root / "Data" / "Harmonized"
    if not harmonized.is_dir():
        raise FileNotFoundError(f"Missing Data/Harmonized under {gld_root}")
    files = sorted(
        path for path in harmonized.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )
    if len(files) != 1:
        raise ValueError(
            f"Expected exactly one supported harmonized file in {harmonized}; found {len(files)}."
        )
    return files[0]


def discover_wave_manifest(identity: SeriesIdentity) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for folder in sorted(identity.series_root.iterdir(), key=lambda path: path.name.casefold()):
        if not folder.is_dir():
            continue
        match = SERIES_FOLDER_RE.fullmatch(folder.name)
        if not match:
            continue
        if match.group("country") != identity.countrycode:
            continue
        if match.group("survey") != identity.survey_name:
            continue
        year = int(match.group("year"))
        if year > identity.current_year:
            continue
        row: dict[str, Any] = {
            "countrycode": identity.countrycode,
            "year": year,
            "survey_name": identity.survey_name,
            "wave_folder": str(folder),
            "gld_root": "",
            "vermast": None,
            "veralt": None,
            "data_file": "",
            "load_status": "pending",
            "message": "",
        }
        try:
            gld_root, vermast, veralt = _canonical_gld_folder(folder, identity, year)
            data_file = find_harmonized_file(gld_root)
            row.update({
                "gld_root": str(gld_root),
                "vermast": vermast,
                "veralt": veralt,
                "data_file": str(data_file),
            })
        except Exception as exc:
            row["load_status"] = "failed"
            row["message"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    if not rows:
        raise ValueError(
            f"No exact {identity.countrycode}_YYYY_{identity.survey_name} folders were found in {identity.series_root}."
        )
    if identity.current_year not in {int(row["year"]) for row in rows}:
        raise ValueError("The current wave folder is not an exact member of the discovered series.")
    return sorted(rows, key=lambda row: int(row["year"]))


def read_harmonized_data(path: str | Path) -> pd.DataFrame:
    data_path = Path(path)
    suffix = data_path.suffix.lower()
    if suffix == ".dta":
        return pd.read_stata(data_path, convert_categoricals=False)
    if suffix == ".csv":
        return pd.read_csv(data_path)
    if suffix == ".parquet":
        return pd.read_parquet(data_path)
    if suffix == ".feather":
        return pd.read_feather(data_path)
    raise ValueError(f"Unsupported harmonized data file type: {suffix}")


def load_waves(manifest: list[dict[str, Any]], age_min: int, age_max: int) -> dict[int, pd.DataFrame]:
    waves: dict[int, pd.DataFrame] = {}
    for row in manifest:
        if row["load_status"] == "failed":
            continue
        try:
            frame = read_harmonized_data(row["data_file"])
            if "age" not in frame.columns:
                raise ValueError("Required age variable is absent.")
            age = pd.to_numeric(frame["age"], errors="coerce")
            frame = frame.loc[age.between(age_min, age_max)].copy()
            if frame.empty:
                raise ValueError(f"No observations aged {age_min}-{age_max}.")
            waves[int(row["year"])] = frame
            row["load_status"] = "loaded"
            row["message"] = f"Loaded {len(frame)} observations aged {age_min}-{age_max}."
        except Exception as exc:
            row["load_status"] = "failed"
            row["message"] = f"{type(exc).__name__}: {exc}"
    return waves
