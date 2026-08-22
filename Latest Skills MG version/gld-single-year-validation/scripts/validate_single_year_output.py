from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

VALID_STATUSES = {"completed", "completed_with_findings", "completed_with_execution_failure"}
VALID_CHECK_STATUSES = {"passed", "flagged", "not_applicable", "not_accessible", "failed"}


def validate(summary_path: Path, checks_path: Path | None = None, schema_path: Path | None = None) -> list[str]:
    errors: list[str] = []
    try:
        payload: dict[str, Any] = json.loads(summary_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Cannot read summary JSON: {exc}"]

    schema_path = schema_path or Path(__file__).resolve().parents[1] / "references" / "validation_output.schema.json"
    try:
        import jsonschema
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft7Validator.check_schema(schema)
        for schema_error in jsonschema.Draft7Validator(schema).iter_errors(payload):
            errors.append(f"Output schema: {schema_error.message}")
    except Exception as exc:
        errors.append(f"Cannot apply output JSON Schema: {exc}")

    required = {"schema_version", "status", "advance_to_step_6", "execution_failed", "content_block", "metadata", "status_counts", "issue_count", "check_count", "outputs"}
    missing = sorted(required - set(payload))
    if missing:
        errors.append(f"Missing summary fields: {', '.join(missing)}")
    if payload.get("schema_version") != "gld-single-year-validation-output-1.0":
        errors.append("Unexpected schema_version")
    if payload.get("status") not in VALID_STATUSES:
        errors.append("Invalid run status")
    if not isinstance(payload.get("advance_to_step_6"), bool):
        errors.append("advance_to_step_6 must be boolean")
    if not isinstance(payload.get("execution_failed"), bool):
        errors.append("execution_failed must be boolean")
    # advance_to_step_6 is no longer the strict inverse of execution_failed: a CONTENT
    # block stops Step 6 without claiming an execution fault. The coherence guard is
    # replaced, not deleted -- these three flags must still agree with one another.
    if not isinstance(payload.get("content_block"), bool):
        errors.append("content_block must be boolean")
    elif payload.get("advance_to_step_6") != (
        not payload.get("execution_failed") and not payload.get("content_block")
    ):
        errors.append(
            "advance_to_step_6 must equal (not execution_failed and not content_block)"
        )
    blocking = payload.get("content_blocking_checks", [])
    if not isinstance(blocking, list) or not all(isinstance(item, str) for item in blocking):
        errors.append("content_blocking_checks must be a list of strings")
    elif payload.get("content_block") is True and not blocking:
        errors.append("content_block=true requires a non-empty content_blocking_checks")
    elif payload.get("content_block") is False and blocking:
        errors.append("content_blocking_checks must be empty when content_block is false")
    if payload.get("status") == "completed_with_execution_failure" and not payload.get("execution_failed"):
        errors.append("Execution-failure status requires execution_failed=true")

    for label, output in payload.get("outputs", {}).items():
        if not Path(output).exists():
            errors.append(f"Declared output does not exist ({label}): {output}")

    checks = checks_path or Path(payload.get("outputs", {}).get("checks_csv", ""))
    if not checks or not checks.exists():
        errors.append("Checks CSV is missing")
        return errors
    try:
        import pandas as pd
        frame = pd.read_csv(checks)
        needed = {"check_id", "family", "status", "description"}
        absent = sorted(needed - set(frame.columns))
        if absent:
            errors.append(f"Checks CSV missing columns: {', '.join(absent)}")
        invalid = sorted(set(frame.get("status", [])) - VALID_CHECK_STATUSES)
        if invalid:
            errors.append(f"Checks CSV has invalid statuses: {', '.join(invalid)}")
        if len(frame) != payload.get("check_count"):
            errors.append("check_count does not equal checks CSV row count")
        if frame["check_id"].duplicated().any():
            errors.append("Checks CSV has duplicate check_id rows")
    except Exception as exc:
        errors.append(f"Cannot validate checks CSV: {exc}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate finalized GLD Step 5 artifacts.")
    parser.add_argument("summary_json", type=Path)
    parser.add_argument("--checks-csv", type=Path)
    parser.add_argument("--schema", type=Path, help="Override the Step 5 output JSON Schema.")
    args = parser.parse_args()
    errors = validate(
        args.summary_json.resolve(),
        args.checks_csv.resolve() if args.checks_csv else None,
        args.schema.resolve() if args.schema else None,
    )
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        raise SystemExit(2)
    print("Step 5 validation artifacts are valid.")


if __name__ == "__main__":
    main()
