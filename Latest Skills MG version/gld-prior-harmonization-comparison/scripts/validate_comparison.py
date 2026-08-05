#!/usr/bin/env python3
"""Validate the JSON Schema and cross-field contract of a Step 4 result."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator


def load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("comparison must be a JSON object")
    return value


def assessment_targets(value: dict[str, Any]) -> set[str]:
    if value["status"] != "compared":
        return set()
    if value["questionnaire_status"] == "changed":
        return {item["target"] for item in value["comparisons"]}
    return {
        item["target"] for item in value["comparisons"]
        if not item.get("code_comparison", {}).get("same", False)
    }


def validate(value: dict[str, Any], require_assessment: bool) -> None:
    schema_path = Path(__file__).resolve().parents[1] / "references" / "comparison.schema.json"
    schema = load(schema_path)
    errors = sorted(Draft7Validator(schema).iter_errors(value), key=lambda error: list(error.path))
    if errors:
        rendered = "; ".join(
            f"{'.'.join(str(part) for part in error.path) or 'root'}: {error.message}"
            for error in errors
        )
        raise ValueError(f"comparison schema validation failed: {rendered}")
    if value["user_review_items"] != []:
        raise ValueError("Step 4 does not create a separate human-review gate")

    status = value["status"]
    comparisons = value["comparisons"]
    if status == "no_prior":
        if value["prior_survey"] is not None or value["prior_kind"] is not None or comparisons:
            raise ValueError("no_prior must have null prior fields and no comparisons")
        if value["questionnaire_status"] != "not_applicable":
            raise ValueError("no_prior must use questionnaire_status not_applicable")
        return

    targets = [item.get("target") for item in comparisons if isinstance(item, dict)]
    if len(targets) != len(comparisons) or len(targets) != len(set(targets)):
        raise ValueError("comparisons need unique target records")
    questionnaire = value["questionnaire_status"]
    for item in comparisons:
        if "source_signature" not in item:
            raise ValueError(f"{item['target']} lacks source_signature")
        if questionnaire == "unchanged" and "code_comparison" not in item:
            raise ValueError(f"{item['target']} lacks code_comparison")
        if questionnaire == "changed" and "code_comparison" in item:
            raise ValueError(f"{item['target']} must not claim detailed code comparison")

    if require_assessment:
        assessment = value.get("assessment")
        if not isinstance(assessment, dict):
            raise ValueError("final comparison lacks assessment")
        notes = assessment.get("notes")
        if not isinstance(notes, dict):
            raise ValueError("assessment notes must be an object")
        expected = assessment_targets(value)
        missing_notes = sorted(target for target in expected if not str(notes.get(target, "")).strip())
        extra_notes = sorted(set(notes) - set(targets))
        if missing_notes:
            raise ValueError("assessment lacks notes for: " + ", ".join(missing_notes))
        if extra_notes:
            raise ValueError("assessment has unknown targets: " + ", ".join(extra_notes))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("--require-assessment", action="store_true")
    args = parser.parse_args()
    try:
        validate(load(args.comparison), args.require_assessment)
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Valid Step 4 comparison: {args.comparison}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
