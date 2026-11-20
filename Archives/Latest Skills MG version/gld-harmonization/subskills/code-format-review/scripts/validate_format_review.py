#!/usr/bin/env python3
"""Validate a Step 3 format-review artifact and its promoted program."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from template_program import read_text, sha256_text


def load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def validate_review(data: dict[str, Any], schema: dict[str, Any], require_passed: bool) -> None:
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda error: list(error.path))
    if errors:
        rendered = "; ".join(
            f"{'.'.join(str(part) for part in error.path) or 'root'}: {error.message}"
            for error in errors
        )
        raise ValueError(f"format-review schema validation failed: {rendered}")

    if data["status"] == "passed":
        if data["violations"]:
            raise ValueError("passed review contains violations")
        failed_checks = [item["name"] for item in data["checks"] if not item["passed"]]
        if failed_checks:
            raise ValueError("passed review contains failed checks: " + ", ".join(failed_checks))
        promotion = data["promotion"]
        if promotion["promoted"] is not True:
            raise ValueError("passed review did not promote the production program")
        program = Path(promotion["production_program"])
        if not program.is_file():
            raise ValueError(f"promoted production program does not exist: {program}")
        actual_hash = sha256_text(read_text(program))
        if promotion["sha256"] != actual_hash:
            raise ValueError("promoted production-program hash does not match the review")
    if require_passed and data["status"] != "passed":
        raise ValueError("review did not pass")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("--require-passed", action="store_true")
    args = parser.parse_args()
    try:
        data = load_object(args.review)
        schema = load_object(Path(__file__).resolve().parents[1] / "references" / "format_review.schema.json")
        validate_review(data, schema, args.require_passed)
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    print("VALID")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
