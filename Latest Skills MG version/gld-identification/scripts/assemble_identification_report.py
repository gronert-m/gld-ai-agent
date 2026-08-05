#!/usr/bin/env python3
"""Assemble GLD identification concept reports and JSON sidecars."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import ValidationError, validate as validate_json_schema

SECTIONS = [
    ("ids", "IDs"),
    ("weights", "Weights"),
    ("geo_significance", "Geographic Significance"),
    ("education", "Education"),
    ("migration", "Migration"),
    ("ind_occ_class", "Industry and Occupation Classification"),
    ("lstatus", "lstatus"),
]

EDUCATION_DEPENDENCIES = {
    "educat7": {
        "required_downstream_targets": ["educat7", "educat5", "educat4"],
        "derivation_chain": {"educat5": "educat7", "educat4": "educat7"},
    },
    "educat5": {
        "required_downstream_targets": ["educat5", "educat4"],
        "derivation_chain": {"educat4": "educat5"},
    },
    "educat4": {
        "required_downstream_targets": ["educat4"],
        "derivation_chain": {},
    },
    "none": {
        "required_downstream_targets": [],
        "derivation_chain": {},
    },
}

def read_text(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Missing required concept report: {path}")
    return path.read_text(encoding="utf-8-sig").strip()


def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing required concept decision: {path}")
    with path.open("r", encoding="utf-8-sig") as f:
        payload = json.load(f)
    if not isinstance(payload, dict):
        raise ValueError(f"JSON sidecar must be an object: {path}")
    return payload


def survey_prefix(survey: dict[str, Any]) -> str:
    """Return the required [CCC]_[YYYY]_[SurveyName]_ filename prefix."""
    cc = survey.get("countrycode")
    yr = survey.get("year")
    sv = survey.get("survey")
    if not isinstance(cc, str) or len(cc) != 3 or cc != cc.upper():
        raise ValueError("survey countrycode must be three uppercase letters")
    if not isinstance(yr, int) or isinstance(yr, bool):
        raise ValueError("survey year must be an integer")
    if not isinstance(sv, str) or not sv.strip():
        raise ValueError("survey name must be a nonempty string")
    return f"{cc}_{yr}_{sv}_"


def normalize_review_item(raw: Any, concept: str) -> dict[str, Any]:
    """Return the stable, structured review-item shape used by the gate."""
    if isinstance(raw, str):
        topic = raw.strip()
        if not topic:
            raise ValueError(f"{concept} contains an empty user_review_items entry")
        return {
            "concept": concept,
            "topic": topic,
            "question": topic,
            "allowed_decisions": ["accept", "custom"],
        }
    if not isinstance(raw, dict):
        raise ValueError(f"{concept} user_review_items entries must be strings or objects")
    topic = str(raw.get("topic") or raw.get("target") or raw.get("question") or "").strip()
    question = str(raw.get("question") or raw.get("prompt") or topic).strip()
    allowed = raw.get("allowed_decisions", ["accept", "custom"])
    if not topic or not question:
        raise ValueError(f"{concept} structured review item needs topic and question")
    if not isinstance(allowed, list) or not allowed:
        raise ValueError(f"{concept} review item allowed_decisions must be a non-empty list")
    allowed = [str(value).strip() for value in allowed]
    if any(not value or "|" in value or "<<<" in value for value in allowed):
        raise ValueError(f"{concept} review item contains an invalid allowed decision")
    return {
        "concept": concept,
        "topic": topic,
        "question": question,
        "allowed_decisions": list(dict.fromkeys(allowed)),
    }



def normalize_education_dependencies(decision: dict[str, Any]) -> dict[str, Any]:
    """Attach and validate the deterministic education target dependency chain."""
    target = decision.get("highest_safe_target")
    if target not in EDUCATION_DEPENDENCIES:
        raise ValueError("education.highest_safe_target must be educat7, educat5, educat4, or none")
    expected = EDUCATION_DEPENDENCIES[target]
    normalized = dict(decision)
    for field, value in expected.items():
        supplied = normalized.get(field)
        if supplied is not None and supplied != value:
            raise ValueError(
                f"education.{field} conflicts with highest_safe_target={target}: "
                f"expected {value}, received {supplied}"
            )
        normalized[field] = value
    return normalized

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Assemble GLD identification report packet.")
    parser.add_argument("--work-dir", required=True, type=Path, help="Work/2 - Identification directory.")
    parser.add_argument("--survey-json", required=True, type=Path, help="JSON object with countrycode/year/survey metadata.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    work_dir = args.work_dir
    work_dir.mkdir(parents=True, exist_ok=True)

    survey = read_json(args.survey_json)
    prefix = survey_prefix(survey)

    report_parts = ["# GLD Identification Report"]
    decisions: dict[str, Any] = {
        "schema_version": "gld-identification-draft-1",
        "survey": survey,
        "user_review_items": [],
    }

    paths = {
        "survey_structure": (
            work_dir / f"{prefix}survey_structure_report.md",
            work_dir / f"{prefix}survey_structure_decision.json",
        ),
        "ids": (work_dir / "ids" / f"{prefix}ids_report.md", work_dir / "ids" / f"{prefix}ids_decision.json"),
        "weights": (work_dir / "weights" / f"{prefix}weights_report.md", work_dir / "weights" / f"{prefix}weights_decision.json"),
        "geo_significance": (
            work_dir / "geo-significance" / f"{prefix}geo_significance_report.md",
            work_dir / "geo-significance" / f"{prefix}geo_significance_decision.json",
        ),
        "education": (work_dir / "education" / f"{prefix}education_report.md", work_dir / "education" / f"{prefix}education_decision.json"),
        "migration": (work_dir / "migration" / f"{prefix}migration_report.md", work_dir / "migration" / f"{prefix}migration_decision.json"),
        "ind_occ_class": (
            work_dir / "ind-occ-class" / f"{prefix}ind_occ_class_report.md",
            work_dir / "ind-occ-class" / f"{prefix}ind_occ_class_decision.json",
        ),
        "lstatus": (work_dir / "lstatus" / f"{prefix}lstatus_report.md", work_dir / "lstatus" / f"{prefix}lstatus_decision.json"),
    }

    structure_report, structure_json = paths["survey_structure"]
    report_parts.append(f"## Survey Structure and Universe\n\n{read_text(structure_report)}")
    decisions["survey_structure"] = read_json(structure_json)
    structure_items = decisions["survey_structure"].get("user_review_items", [])
    if not isinstance(structure_items, list):
        raise ValueError("survey_structure.user_review_items must be a list")
    decisions["user_review_items"].extend(
        normalize_review_item(item, "survey_structure") for item in structure_items
    )

    for key, title in SECTIONS:
        report_path, json_path = paths[key]
        report_parts.append(f"## {title}\n\n{read_text(report_path)}")
        decisions[key] = read_json(json_path)
        if key == "education":
            decisions[key] = normalize_education_dependencies(decisions[key])
        review_items = decisions[key].get("user_review_items", [])
        if isinstance(review_items, list):
            decisions["user_review_items"].extend(
                normalize_review_item(item, key) for item in review_items
            )
        else:
            raise ValueError(f"{key}.user_review_items must be a list")

    for index, item in enumerate(decisions["user_review_items"], start=1):
        item["id"] = f"REV-{index:03d}"

    if decisions["user_review_items"]:
        items = "\n".join(
            f"- [{item['id']}] **{item['concept']}: {item['topic']}**: {item['question']}"
            for item in decisions["user_review_items"]
        )
    else:
        items = "None."
    report_parts.append(f"## User Review Items\n\n{items}")

    reviewer_parts = [
        "## Reviewer Notes",
        "Human-in-the-loop channel (same `<<< ... >>>` format as the Step 1 report). "
        "`gld-identification-review` validates these responses. "
        "Do not change item ids or field names.",
    ]
    if decisions["user_review_items"]:
        for item in decisions["user_review_items"]:
            choices = " | ".join(item["allowed_decisions"])
            reviewer_parts.extend([
                f"### [{item['id']}] {item['topic']}",
                f"Question: {item['question']}",
                f"- Decision:    <<< {choices} >>>",
                "- Explanation: <<<  >>>",
            ])
    else:
        reviewer_parts.append("No issue-specific responses are required.")
    reviewer_parts.extend([
        "## Review Approval",
        "Complete this block after reviewing the full report. "
        "`gld-identification-review` validates it before the Step 3+ chain may start.",
        "- Status:      <<< approve | revise | reject >>>",
        "- Reviewer:    <<<  >>>",
        "- Explanation: <<<  >>>",
    ])
    report_parts.append("\n\n".join(reviewer_parts))

    output_report = work_dir / f"{prefix}Identification_Report.md"
    output_json = work_dir / f"{prefix}Identification_Decisions.json"
    schema_path = Path(__file__).resolve().parents[1] / "references" / "identification_decisions.schema.json"
    validate_json_schema(instance=decisions, schema=read_json(schema_path))
    output_report.write_text("\n\n".join(report_parts).rstrip() + "\n", encoding="utf-8")
    output_json.write_text(json.dumps(decisions, indent=2), encoding="utf-8")

    print(f"Wrote {output_report}")
    print(f"Wrote {output_json}")
    return 0


def cli() -> int:
    try:
        return main()
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        print(f"IDENTIFICATION ASSEMBLY FAILED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(cli())

