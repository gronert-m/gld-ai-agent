from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path("/Users/angelosantos/Documents/GitHub/gld-ai-agent/Codes/Summarized Data/gld_var_profile")
DEFAULT_OUTPUT_STUB = "geo_2023_raw"


@dataclass(frozen=True)
class CandidateRule:
    gld_domain: str
    gld_target: str
    name_patterns: tuple[str, ...]
    label_patterns: tuple[str, ...]
    type_bonus: tuple[str, ...] = ()
    file_patterns: tuple[str, ...] = ()
    name_score: int = 5
    label_score: int = 4
    type_score: int = 2
    file_score: int = 2
    review_if_not_strong: bool = True


RULES = [
    CandidateRule("ids", "hhid", ("diaryid", "hhid", "householdid", "household_id"), ("unique id of household", "household id"), ("numeric_id", "string_id", "continuous")),
    CandidateRule("ids", "uid", ("uid",), ("unique id of household in a quarter",), ("continuous", "numeric_id")),
    CandidateRule("ids", "pid", ("pid", "personid", "person_id"), ("person id", "personal id"), ("numeric_id", "string_id")),
    CandidateRule("ids", "memberno", ("memberno", "member_no", "line", "lineno"), ("member number", "household member number"), ("categorical", "continuous")),
    CandidateRule("survey_timing", "year", ("year",), ("year of the interview", "survey year"), ("constant", "categorical")),
    CandidateRule("survey_timing", "quarter", ("quarterno", "quarter"), ("quarter",), ("categorical",)),
    CandidateRule("survey_timing", "month", ("month",), ("month of the interview", "month"), ("categorical",)),
    CandidateRule("demographics", "sex", ("sex",), ("sex", "gender"), ("binary", "categorical")),
    CandidateRule("demographics", "age", ("age",), ("age",), ("continuous", "categorical")),
    CandidateRule("demographics", "marital_status", ("marital",), ("marital", "marriage"), ("categorical",)),
    CandidateRule("demographics", "relation_to_head", ("relationship", "relation"), ("relationship towards the head", "relationship to the head", "head of the household"), ("categorical",)),
    CandidateRule("demographics", "spouse_pointer", ("spouse",), ("spouse", "partner"), ("categorical", "continuous")),
    CandidateRule("demographics", "mother_pointer", ("mother",), ("mother", "guardian"), ("categorical", "continuous")),
    CandidateRule("demographics", "father_pointer", ("father",), ("father", "guardian"), ("categorical", "continuous")),
    CandidateRule("demographics", "household_size", ("family_size", "hhsize", "householdsize"), ("household size",), ("continuous", "categorical")),
    CandidateRule("demographics", "children_0_17", ("children_0_17", "child"), ("children aged 0-17",), ("categorical", "continuous")),
    CandidateRule("geography", "region", ("region",), ("region",), ("categorical",)),
    CandidateRule("geography", "urban_rural", ("urban", "rural"), ("urban", "rural", "settlement"), ("binary", "categorical")),
    CandidateRule("education", "education_level", ("educ", "education", "school", "isced"), ("education", "school", "isced"), ("categorical", "continuous")),
    CandidateRule("labor", "employment_status", ("status", "labstat", "lstatus"), ("employment status", "labour status", "labor status"), ("categorical", "binary")),
    CandidateRule("labor", "job_search", ("job_seeker", "seeker", "search"), ("job seeker", "looking for work", "sought work"), ("binary", "categorical")),
    CandidateRule("labor", "supervisory_role", ("supervisory", "supervision"), ("supervisory", "under supervision"), ("binary", "categorical")),
    CandidateRule("hours", "hours_worked", ("hours", "hour"), ("hours worked", "usual hours", "actual hours"), ("continuous", "categorical")),
    CandidateRule("earnings", "earnings_main_job", ("earnings", "wage", "salary", "income"), ("earnings", "wage", "salary", "income"), ("categorical", "continuous")),
    CandidateRule("occupation", "occupation_code", ("occupation", "occup", "isco"), ("occupation", "isco"), ("categorical", "continuous")),
    CandidateRule("industry", "industry_code", ("industry", "isic", "nace", "brunch"), ("industry", "isic", "nace"), ("categorical", "continuous")),
    CandidateRule("weights", "sampling_weight", ("weights", "weight", "wgt", "p_weights", "pweight"), ("weights", "weight", "sampling weight"), ("continuous", "categorical")),
]


CANDIDATE_COLUMNS = [
    "gld_domain",
    "gld_target",
    "raw_file",
    "raw_var",
    "raw_label",
    "rule_based_type",
    "candidate_score",
    "candidate_strength",
    "candidate_reason",
    "existing_review_flag",
    "needs_manual_review",
]


def contains_any(text: str, patterns: tuple[str, ...]) -> list[str]:
    normalized = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    found: list[str] = []
    for pat in patterns:
        norm_pat = re.sub(r"[^a-z0-9]+", " ", pat.lower()).strip()
        if not norm_pat:
            continue
        if re.search(rf"(^| )" + re.escape(norm_pat) + r"( |$)", normalized):
            found.append(pat)
    return found


def candidate_strength(score: int) -> str:
    if score >= 11:
        return "strong"
    if score >= 7:
        return "moderate"
    return "weak"


def make_reason(name_hits: list[str], label_hits: list[str], type_hit: str | None, file_hits: list[str]) -> str:
    parts: list[str] = []
    if name_hits:
        parts.append("name hit: " + ", ".join(name_hits))
    if label_hits:
        parts.append("label hit: " + ", ".join(label_hits))
    if type_hit:
        parts.append("type bonus: " + type_hit)
    if file_hits:
        parts.append("file hint: " + ", ".join(file_hits))
    return "; ".join(parts)


def build_candidates(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []

    for _, row in df.iterrows():
        raw_var = str(row["variable"])
        raw_label = "" if pd.isna(row["variable_label"]) else str(row["variable_label"])
        raw_file = str(row["source_dataset"])
        rule_type = str(row["rule_based_type"])
        review_flag = str(row["review_flag"])

        name_text = raw_var.lower()
        label_text = raw_label.lower()
        file_text = raw_file.lower()

        for rule in RULES:
            name_hits = contains_any(name_text, rule.name_patterns)
            label_hits = contains_any(label_text, rule.label_patterns)
            file_hits = contains_any(file_text, rule.file_patterns) if rule.file_patterns else []
            type_hit = rule_type if rule_type in rule.type_bonus else None

            score = 0
            if name_hits:
                score += rule.name_score
            if label_hits:
                score += rule.label_score
            if type_hit:
                score += rule.type_score
            if file_hits:
                score += rule.file_score

            if score == 0:
                continue

            if not (name_hits or label_hits or file_hits):
                continue

            strength = candidate_strength(score)
            needs_manual_review = "yes"
            if strength == "strong" and review_flag == "none" and not rule.review_if_not_strong:
                needs_manual_review = "no"
            elif strength == "strong" and review_flag == "none":
                needs_manual_review = "no"

            rows.append(
                {
                    "gld_domain": rule.gld_domain,
                    "gld_target": rule.gld_target,
                    "raw_file": raw_file,
                    "raw_var": raw_var,
                    "raw_label": raw_label,
                    "rule_based_type": rule_type,
                    "candidate_score": score,
                    "candidate_strength": strength,
                    "candidate_reason": make_reason(name_hits, label_hits, type_hit, file_hits),
                    "existing_review_flag": review_flag,
                    "needs_manual_review": needs_manual_review,
                }
            )

    out = pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
    if out.empty:
        return out

    out = out.sort_values(
        by=["gld_domain", "gld_target", "candidate_score", "raw_file", "raw_var"],
        ascending=[True, True, False, True, True],
    ).reset_index(drop=True)
    return out


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create a first-pass GLD candidate mapping from the raw variable "
            "profile. The rules are transparent keyword hints for manual "
            "review, not final harmonization decisions."
        )
    )
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--output-stub", default=DEFAULT_OUTPUT_STUB)
    parser.add_argument("--profile-csv", type=Path)
    parser.add_argument("--out-csv", type=Path)
    parser.add_argument("--out-xlsx", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    profile_csv = args.profile_csv or (
        args.project_root / "output" / "csv" / f"{args.output_stub}_variable_profile_combined.csv"
    )
    out_csv = args.out_csv or (
        args.project_root / "output" / "candidate_csv" / f"{args.output_stub}_gld_candidate_mapping.csv"
    )
    out_xlsx = args.out_xlsx or (
        args.project_root / "output" / "candidate_xlsx" / f"{args.output_stub}_gld_candidate_mapping.xlsx"
    )

    if not profile_csv.exists():
        raise FileNotFoundError(f"Profile CSV not found: {profile_csv}")

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_xlsx.parent.mkdir(parents=True, exist_ok=True)

    try:
        df = pd.read_csv(profile_csv, encoding="utf-8")
    except UnicodeDecodeError:
        df = pd.read_csv(profile_csv, encoding="latin-1")
    out = build_candidates(df)

    out.to_csv(out_csv, index=False)
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
        out.to_excel(writer, index=False, sheet_name="candidate_mapping")

    print(f"Wrote {len(out)} candidate rows")
    print(out_csv)
    print(out_xlsx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
