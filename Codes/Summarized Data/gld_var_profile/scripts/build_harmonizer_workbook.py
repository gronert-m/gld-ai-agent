from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path("/Users/angelosantos/Documents/GitHub/gld-ai-agent/Codes/Summarized Data/gld_var_profile")
DEFAULT_OUTPUT_STUB = "geo_2023_raw"


SECTION_LABELS = {
    "ids": "ID",
    "survey_timing": "survey timing",
    "demographics": "demographics",
    "geography": "geography",
    "education": "education",
    "labor": "labor status",
    "hours": "hours of work",
    "earnings": "labor income",
    "occupation": "occupation",
    "industry": "industry",
    "weights": "weight",
}


def read_csv_flexible(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(path, encoding="utf-8")
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="latin-1")


def build_profile_with_sections(
    profile: pd.DataFrame, candidates: pd.DataFrame
) -> pd.DataFrame:
    candidates = candidates.copy()

    # Only keep genuinely useful routing hints for the profile sheet.
    if candidates.empty or "candidate_strength" not in candidates.columns:
        profile["likely_gld_section"] = ""
        profile["likely_gld_target"] = ""
        profile["candidate_strength"] = ""
        profile["candidate_reason"] = ""
        return profile

    candidates = candidates[candidates["candidate_strength"].isin(["strong", "moderate"])].copy()

    if candidates.empty:
        profile["likely_gld_section"] = ""
        profile["likely_gld_target"] = ""
        profile["candidate_strength"] = ""
        profile["candidate_reason"] = ""
        return profile

    candidates["likely_gld_section"] = candidates["gld_domain"].map(SECTION_LABELS).fillna("")

    candidates = candidates.sort_values(
        by=["raw_file", "raw_var", "candidate_score", "candidate_strength"],
        ascending=[True, True, False, True],
    )

    top = candidates.drop_duplicates(subset=["raw_file", "raw_var"], keep="first")[
        ["raw_file", "raw_var", "likely_gld_section", "gld_target", "candidate_strength", "candidate_reason"]
    ].rename(
        columns={
            "raw_file": "source_dataset",
            "raw_var": "variable",
            "gld_target": "likely_gld_target",
            "candidate_strength": "candidate_strength",
            "candidate_reason": "candidate_reason",
        }
    )

    merged = profile.merge(top, on=["source_dataset", "variable"], how="left")
    merged["likely_gld_section"] = merged["likely_gld_section"].fillna("")
    merged["likely_gld_target"] = merged["likely_gld_target"].fillna("")
    merged["candidate_strength"] = merged["candidate_strength"].fillna("")
    merged["candidate_reason"] = merged["candidate_reason"].fillna("")

    cols = [
        "source_dataset",
        "variable",
        "variable_label",
        "likely_gld_section",
        "likely_gld_target",
        "candidate_strength",
        "candidate_reason",
        "storage_type",
        "display_format",
        "value_label_name",
        "total_obs",
        "nonmissing",
        "missing",
        "distinct_nonmissing",
        "mean",
        "min",
        "max",
        "rule_based_type",
        "classification_reason",
        "review_flag",
    ]
    return merged[cols]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build the harmonizer-facing workbook from the raw variable "
            "profile, categorical-value dictionary, and GLD candidate hints."
        )
    )
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--output-stub", default=DEFAULT_OUTPUT_STUB)
    parser.add_argument("--profile-csv", type=Path)
    parser.add_argument("--categorical-csv", type=Path)
    parser.add_argument("--candidate-csv", type=Path)
    parser.add_argument("--out-xlsx", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    profile_csv = args.profile_csv or (
        args.project_root / "output" / "csv" / f"{args.output_stub}_variable_profile_combined.csv"
    )
    categorical_csv = args.categorical_csv or (
        args.project_root / "output" / "categorical_csv" / f"{args.output_stub}_categorical_breakdown_combined.csv"
    )
    candidate_csv = args.candidate_csv or (
        args.project_root / "output" / "candidate_csv" / f"{args.output_stub}_gld_candidate_mapping.csv"
    )
    out_xlsx = args.out_xlsx or (
        args.project_root / "output" / f"{args.output_stub}_harmonizer_workbook.xlsx"
    )

    profile = read_csv_flexible(profile_csv)
    categorical = read_csv_flexible(categorical_csv)
    candidates = read_csv_flexible(candidate_csv)

    profile_sheet = build_profile_with_sections(profile, candidates)
    categorical_sheet = categorical.copy()

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
        profile_sheet.to_excel(writer, index=False, sheet_name="raw_variable_profile")
        categorical_sheet.to_excel(writer, index=False, sheet_name="categorical_values")

    print(out_xlsx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
