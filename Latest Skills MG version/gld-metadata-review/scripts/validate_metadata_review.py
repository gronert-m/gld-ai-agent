#!/usr/bin/env python3
"""Validate a completed Step 1 report and write its review gate artifact."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import ValidationError, validate as validate_json_schema

ITEM_HEADING = re.compile(r"^### \[(ITEM-\d{3,})\].*$", re.MULTILINE)
PLACEHOLDER = re.compile(r"<<<.*?>>>", re.DOTALL)
ALLOWED_ITEM_DECISIONS = {"accept-data", "accept-doc", "custom"}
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


def expected_item_ids(comparison: dict[str, Any]) -> list[str]:
    count = 0
    ids: list[str] = []
    for unit in comparison.get("units", []):
        for finding in unit.get("findings", []):
            if finding.get("status") == "disagree":
                count += 1
                ids.append(f"ITEM-{count:03d}")
    return ids


def parse_items(text: str) -> list[dict[str, str]]:
    matches = list(ITEM_HEADING.finditer(text))
    parsed: list[dict[str, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[match.end():end]
        decision = field(block, "Decision").lower()
        if decision not in ALLOWED_ITEM_DECISIONS:
            allowed = ", ".join(sorted(ALLOWED_ITEM_DECISIONS))
            raise ValueError(f"{match.group(1)} decision must be one of: {allowed}")
        parsed.append({
            "id": match.group(1),
            "decision": decision,
            "explanation": field(block, "Explanation"),
        })
    return parsed


def approval_block(text: str) -> dict[str, str]:
    heading = re.search(r"^## (?:\d+\.\s*)?Review Approval\s*$", text, re.MULTILINE)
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
    suffix = "_Metadata_Comparison.md"
    if not report.name.endswith(suffix):
        raise ValueError("Report filename must end with _Metadata_Comparison.md or --out must be supplied")
    prefix = report.name[:-len(suffix)]
    return report.with_name(f"{prefix}_Metadata_Review_Approval.json")


def validate(report: Path, comparison_path: Path) -> dict[str, Any]:
    raw = report.read_bytes()
    comparison_raw = comparison_path.read_bytes()
    text = raw.decode("utf-8-sig")
    comparison = load_json(comparison_path)
    items = parse_items(text)
    expected = expected_item_ids(comparison)
    actual = [item["id"] for item in items]
    if len(actual) != len(set(actual)):
        raise ValueError("Duplicate ITEM ids in completed report")
    if actual != expected:
        raise ValueError(f"ITEM ids do not match expected findings: expected {expected}, found {actual}")
    approval = approval_block(text)
    meta = comparison.get("meta", {})
    survey = {
        "countrycode": meta.get("country", ""),
        "year": meta.get("year", ""),
        "survey": meta.get("survey", ""),
    }
    if not all(str(value).strip() for value in survey.values()):
        raise ValueError("Comparison JSON is missing survey metadata")
    return {
        "schema_version": "gld-review-approval-draft-1",
        "stage": "metadata-review",
        "survey": survey,
        **approval,
        "source_report": report.name,
        "source_report_sha256": hashlib.sha256(raw).hexdigest(),
        "source_sidecar": comparison_path.name,
        "source_sidecar_sha256": hashlib.sha256(comparison_raw).hexdigest(),
        "items": items,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate completed GLD metadata review")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--comparison-json", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = validate(args.report, args.comparison_json)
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
    print("GATE OPEN: metadata review approved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
