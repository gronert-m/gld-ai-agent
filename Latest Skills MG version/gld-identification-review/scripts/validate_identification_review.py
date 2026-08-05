#!/usr/bin/env python3
"""Validate a completed Step 2 report and write its review gate artifact."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import ValidationError, validate as validate_json_schema

REV_HEADING = re.compile(r"^### \[(REV-\d{3,})\].*$", re.MULTILINE)
APPROVAL_HEADING = re.compile(r"^## Review Approval\s*$", re.MULTILINE)
PLACEHOLDER = re.compile(r"<<<.*?>>>", re.DOTALL)
ALLOWED_STATUS = {"approve": "approved", "revise": "revise", "reject": "reject"}


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def field(block: str, name: str) -> str:
    match = re.search(rf"^-\s*{re.escape(name)}:\s*(.*?)\s*$", block, re.MULTILINE)
    if not match:
        raise ValueError(f"Missing field '{name}'")
    value = match.group(1).strip()
    if not value or PLACEHOLDER.search(value):
        raise ValueError(f"Field '{name}' is incomplete")
    return value


def expected_items(decisions: dict[str, Any]) -> list[dict[str, Any]]:
    items = decisions.get("user_review_items", [])
    if not isinstance(items, list):
        raise ValueError("Identification decisions user_review_items must be a list")
    required = {"id", "concept", "topic", "question", "allowed_decisions"}
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict) or not required.issubset(item):
            raise ValueError(f"user_review_items[{index}] is not a structured review item")
        if item["id"] != f"REV-{index:03d}":
            raise ValueError("Identification review ids are not stable sequential REV-nnn values")
        allowed = item["allowed_decisions"]
        if not isinstance(allowed, list) or not allowed:
            raise ValueError(f"{item['id']} has no allowed decisions")
    return items


def parse_responses(text: str, expected: list[dict[str, Any]]) -> list[dict[str, str]]:
    matches = list(REV_HEADING.finditer(text))
    approval = APPROVAL_HEADING.search(text)
    parsed: list[dict[str, str]] = []
    by_id = {item["id"]: item for item in expected}
    for index, match in enumerate(matches):
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        if approval and approval.start() > match.start():
            next_start = min(next_start, approval.start())
        block = text[match.end():next_start]
        item_id = match.group(1)
        if item_id not in by_id:
            raise ValueError(f"Unexpected review id in report: {item_id}")
        decision = field(block, "Decision")
        if decision not in by_id[item_id]["allowed_decisions"]:
            allowed = ", ".join(by_id[item_id]["allowed_decisions"])
            raise ValueError(f"{item_id} decision must be one of: {allowed}")
        parsed.append({
            "id": item_id,
            "concept": str(by_id[item_id]["concept"]),
            "topic": str(by_id[item_id]["topic"]),
            "decision": decision,
            "explanation": field(block, "Explanation"),
        })
    actual_ids = [item["id"] for item in parsed]
    expected_ids = [item["id"] for item in expected]
    if len(actual_ids) != len(set(actual_ids)):
        raise ValueError("Duplicate REV ids in completed report")
    if actual_ids != expected_ids:
        raise ValueError(f"REV ids do not match decisions JSON: expected {expected_ids}, found {actual_ids}")
    return parsed


def approval_block(text: str) -> dict[str, str]:
    heading = APPROVAL_HEADING.search(text)
    if not heading:
        raise ValueError("Missing Review Approval section")
    block = text[heading.end():]
    raw_status = field(block, "Status").lower()
    if raw_status not in ALLOWED_STATUS:
        raise ValueError("Review Approval Status must be approve, revise, or reject")
    return {
        "status": ALLOWED_STATUS[raw_status],
        "reviewer": field(block, "Reviewer"),
        "explanation": field(block, "Explanation"),
    }


def default_output(report: Path) -> Path:
    suffix = "_Identification_Report.md"
    if not report.name.endswith(suffix):
        raise ValueError("Report filename must end with _Identification_Report.md or --out must be supplied")
    prefix = report.name[:-len(suffix)]
    return report.with_name(f"{prefix}_Identification_Review_Approval.json")


def validate(report: Path, decisions_path: Path) -> dict[str, Any]:
    raw = report.read_bytes()
    decisions_raw = decisions_path.read_bytes()
    text = raw.decode("utf-8-sig")
    decisions = load_json(decisions_path)
    schema_path = Path(__file__).resolve().parents[2] / "gld-identification" / "references" / "identification_decisions.schema.json"
    validate_json_schema(instance=decisions, schema=load_json(schema_path))
    expected = expected_items(decisions)
    responses = parse_responses(text, expected)
    approval = approval_block(text)
    survey = decisions.get("survey", {})
    if not isinstance(survey, dict) or not all(
        str(survey.get(key, "")).strip() for key in ("countrycode", "year", "survey")
    ):
        raise ValueError("Identification decisions are missing survey metadata")
    return {
        "schema_version": "gld-review-approval-draft-1",
        "stage": "identification-review",
        "survey": {key: survey[key] for key in ("countrycode", "year", "survey")},
        **approval,
        "source_report": report.name,
        "source_report_sha256": hashlib.sha256(raw).hexdigest(),
        "source_sidecar": decisions_path.name,
        "source_sidecar_sha256": hashlib.sha256(decisions_raw).hexdigest(),
        "items": responses,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate completed GLD identification review")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--decisions-json", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = validate(args.report, args.decisions_json)
        schema = load_json(Path(__file__).resolve().parents[1] / "references" / "review_approval.schema.json")
        validate_json_schema(instance=payload, schema=schema)
        output = args.out or default_output(args.report)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {output}")
    if payload["status"] != "approved":
        print(f"GATE CLOSED: review status is {payload['status']}", file=sys.stderr)
        return 3
    print("GATE OPEN: identification review approved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
