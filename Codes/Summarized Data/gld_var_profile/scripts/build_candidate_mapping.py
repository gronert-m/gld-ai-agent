from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path.cwd()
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
    CandidateRule("ids", "pid", ("pid", "personid", "person_id"), ("person id", "personal id"), ("numeric_id", "string_id")),
    CandidateRule("ids", "psu", ("psu", "cluster", "ea", "enumeration_area"), ("primary sampling unit", "cluster", "enumeration area"), ("numeric_id", "categorical", "continuous")),
    CandidateRule("ids", "strata", ("strata", "stratum"), ("strata", "stratum"), ("categorical", "continuous")),
    CandidateRule("survey_timing", "int_year", ("int_year", "interview_year", "survey_year"), ("year of the interview", "survey year", "interview year"), ("constant", "categorical")),
    CandidateRule("survey_timing", "int_month", ("int_month", "interview_month", "survey_month"), ("month of the interview", "interview month"), ("categorical",)),
    CandidateRule("demographics", "male", ("sex", "male", "gender"), ("sex", "gender", "male", "female"), ("binary", "categorical")),
    CandidateRule("demographics", "age", ("age",), ("age",), ("continuous",)),
    CandidateRule("demographics", "marital", ("marital",), ("marital", "marriage"), ("categorical",)),
    CandidateRule("demographics", "relationharm", ("relationship", "relation", "relhead"), ("relationship towards the head", "relationship to the head", "head of the household"), ("categorical",)),
    CandidateRule("geography", "subnatid1", ("province", "region", "state", "governorate", "department"), ("province", "region", "state", "governorate", "department"), ("categorical",)),
    CandidateRule("geography", "subnatid2", ("district", "county", "municipality", "commune"), ("district", "county", "municipality", "commune"), ("categorical",)),
    CandidateRule("geography", "urban", ("urban", "rural"), ("urban", "rural", "settlement"), ("binary", "categorical")),
    CandidateRule("education", "educat7", ("educat", "educ_level", "education_level", "attainment", "isced"), ("educational attainment", "highest level", "level completed", "isced"), ("categorical", "continuous")),
    CandidateRule("education", "educy", ("educy", "grade", "years_school", "years_educ", "yearseduc"), ("years of education", "grade completed", "years at school"), ("categorical", "continuous")),
    CandidateRule("labor", "lstatus", ("lstatus", "labstat", "labor_status", "labour_status", "activity_status", "econ_status", "ecstat"), ("employment status", "labour status", "labor status", "activity status", "economic status"), ("categorical", "binary")),
    CandidateRule("labor", "lstatus", ("job_seeker", "seeker", "search", "available", "availability"), ("job seeker", "looking for work", "sought work", "available for work"), ("binary", "categorical")),
    CandidateRule("labor", "potential_lf", ("plf", "potential_lf"), ("potential labour force", "potential labor force"), ("binary", "categorical")),
    CandidateRule("labor", "nlfreason", ("nlfreason", "inactive_reason", "reason_inactive", "reason_not_working"), ("reason for inactivity", "reason not working", "not in labor force"), ("categorical",)),
    CandidateRule("labor", "empstat", ("empstat", "employment_status", "status_in_employment", "class_worker", "worker_status"), ("status in employment", "class of worker", "employee", "self-employed", "employer"), ("categorical",)),
    CandidateRule("labor", "ocusec", ("ocusec", "sector", "public", "private", "ownership", "enterprise_type", "employer_type"), ("public sector", "private sector", "ownership", "enterprise type", "employer type"), ("categorical",)),
    CandidateRule("hours", "whours", ("whours", "usual_hours", "actual_hours", "worked_hours"), ("hours worked", "usual hours", "actual hours"), ("continuous",)),
    CandidateRule("earnings", "wage_no_compen", ("earnings", "wage", "salary", "pay", "remuneration", "labor_income", "labour_income", "work_income"), ("earnings", "wage", "salary", "pay", "remuneration", "labor income", "labour income", "work income", "net income"), ("continuous",)),
    CandidateRule("earnings", "unitwage", ("unitwage", "pay_period", "payment_frequency", "wage_period", "income_period"), ("payment frequency", "pay period", "wage period", "income period"), ("categorical",)),
    CandidateRule("occupation", "occup_isco", ("occupation", "occup", "isco", "occupation_code", "occup_code"), ("occupation", "isco", "international standard classification"), ("categorical", "continuous")),
    CandidateRule("occupation", "occup", ("occupation_converted", "occup_converted", "occupation_group", "occup_group", "major_group"), ("occupation group", "major group", "one digit"), ("categorical",), name_score=10),
    CandidateRule("industry", "industrycat_isic", ("industry", "isic", "nace", "branch", "brunch"), ("industry", "isic", "nace"), ("categorical", "continuous")),
    CandidateRule("industry", "industrycat10", ("industry_converted", "branch_converted", "brunch_converted", "industry_section", "sector_activity"), ("section level", "industry section", "sector of activity"), ("categorical",), name_score=10),
    CandidateRule("migration", "migrated_binary", ("migration", "migrant", "moved", "previous_residence"), ("migration", "migrant", "moved", "previous residence"), ("binary", "categorical")),
    CandidateRule("migration", "migrated_years", ("years_since_migration", "duration_residence", "years_residence"), ("years since migration", "duration of residence", "years of residence"), ("categorical", "continuous")),
    CandidateRule("migration", "migrated_from_code", ("birthplace", "previous_residence", "prev_province", "origin"), ("birthplace", "previous residence", "previous province", "place of origin"), ("categorical", "continuous")),
    CandidateRule("weights", "weight", ("weights", "weight", "wgt", "p_weights", "pweight"), ("weights", "weight", "sampling weight"), ("continuous", "categorical")),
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
        df = pd.read_csv(profile_csv, encoding="utf-8", dtype=str, keep_default_na=False)
    except UnicodeDecodeError:
        df = pd.read_csv(profile_csv, encoding="latin-1", dtype=str, keep_default_na=False)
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
