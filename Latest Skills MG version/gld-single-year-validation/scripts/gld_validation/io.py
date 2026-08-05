from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd


SUPPORTED_DATA_SUFFIXES = {".dta", ".csv", ".parquet", ".feather"}
STEP5_FOLDER = "5 - Single Year Validation"


def resolve_survey_root(path: str | Path) -> Path:
    root = Path(path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Survey root does not exist: {root}")
    return root


def find_harmonized_file(survey_root: Path) -> Path:
    harmonized = survey_root / "Data" / "Harmonized"
    if not harmonized.exists():
        raise FileNotFoundError(f"Missing Data/Harmonized under {survey_root}")
    files = [
        p for p in harmonized.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_DATA_SUFFIXES
    ]
    if len(files) != 1:
        raise ValueError(
            f"Expected exactly one harmonized data file in {harmonized}, found {len(files)}"
        )
    return files[0]


def ensure_work_folder(survey_root: Path) -> Path:
    work = survey_root / "Work" / STEP5_FOLDER
    work.mkdir(parents=True, exist_ok=True)
    return work


def read_harmonized_data(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".dta":
        return pd.read_stata(path, convert_categoricals=False)
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix == ".feather":
        return pd.read_feather(path)
    raise ValueError(f"Unsupported harmonized data file type: {path.suffix}")


def derive_run_metadata(df: pd.DataFrame, survey_root: Path, data_file: Path) -> dict[str, Any]:
    def one_value(column: str) -> Any:
        if column not in df.columns:
            return None
        non_missing = df[column].dropna().unique()
        if len(non_missing) == 1:
            return non_missing[0].item() if hasattr(non_missing[0], "item") else non_missing[0]
        return None

    return {
        "survey_root": str(survey_root),
        "data_file": str(data_file),
        "folder_name": survey_root.name,
        "countrycode": one_value("countrycode"),
        "year": one_value("year"),
        "survname": one_value("survname"),
        "survey": one_value("survey"),
    }


def survey_prefix(metadata: dict[str, Any], survey_root: Path) -> str:
    """Return a stable CCC_YYYY_Survey prefix, falling back to folder identity."""
    country = metadata.get("countrycode")
    year = metadata.get("year")
    survey = metadata.get("survname") or metadata.get("survey")
    if country is not None and year is not None and survey:
        return f"{country}_{int(year)}_{survey}"
    name = survey_root.name
    marker = name.upper().find("_V")
    return name[:marker] if marker > 0 else name
