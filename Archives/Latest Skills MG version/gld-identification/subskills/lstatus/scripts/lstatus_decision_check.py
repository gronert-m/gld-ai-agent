#!/usr/bin/env python3
"""Validate an lstatus decision JSON handoff."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

VALID_ICLS = {"ICLS-13", "ICLS-19", "mixed", "unclear"}
VALID_STATUS = {1, 2, 3}
REQUIRED_TOP = {"schema_version", "survey", "icls_decision", "lstatus_7day", "lstatus_12month", "user_review_items"}
REQUIRED_ROW = {"lstatus", "variable", "condition", "notes"}


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as f:
        payload = json.load(f)
    if not isinstance(payload, dict):
        raise ValueError("Decision JSON must be an object")
    return payload


def require_keys(obj: dict[str, Any], keys: set[str], where: str) -> None:
    missing = sorted(keys - set(obj))
    if missing:
        raise ValueError(f"{where} missing keys: {', '.join(missing)}")


def validate_rows(rows: Any, where: str) -> None:
    if not isinstance(rows, list):
        raise ValueError(f"{where} must be a list")
    for idx, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"{where}[{idx}] must be an object")
        require_keys(row, REQUIRED_ROW, f"{where}[{idx}]")
        if row["lstatus"] not in VALID_STATUS:
            raise ValueError(f"{where}[{idx}].lstatus must be one of 1, 2, 3")
        for key in ["variable", "condition", "notes"]:
            if not isinstance(row[key], str) or row[key].strip() == "":
                raise ValueError(f"{where}[{idx}].{key} must be a non-empty string")


def validate(payload: dict[str, Any]) -> None:
    require_keys(payload, REQUIRED_TOP, "root")
    icls = payload["icls_decision"]
    if not isinstance(icls, dict):
        raise ValueError("icls_decision must be an object")
    require_keys(icls, {"version", "encoded_concept", "variables", "wording", "confidence", "note"}, "icls_decision")
    if icls["version"] not in VALID_ICLS:
        raise ValueError(f"icls_decision.version must be one of {sorted(VALID_ICLS)}")
    validate_rows(payload["lstatus_7day"], "lstatus_7day")
    validate_rows(payload["lstatus_12month"], "lstatus_12month")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate lstatus_decision.json")
    parser.add_argument("decision_json", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = load_json(args.decision_json)
    validate(payload)
    print("OK: lstatus decision JSON is valid")
    print(f"ICLS: {payload['icls_decision']['version']}")
    print(f"7-day rows: {len(payload['lstatus_7day'])}")
    print(f"12-month rows: {len(payload['lstatus_12month'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



