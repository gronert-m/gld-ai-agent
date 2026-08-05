#!/usr/bin/env python3
"""Verify the approved Step 2 handoff before harmonization starts."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from jsonschema import ValidationError, validate as validate_json_schema


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Step 2 identification-review approval")
    parser.add_argument("--approval-json", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--decisions-json", required=True, type=Path)
    args = parser.parse_args()
    try:
        approval = json.loads(args.approval_json.read_text(encoding="utf-8-sig"))
        schema_path = Path(__file__).resolve().parents[2] / "gld-identification-review" / "references" / "review_approval.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8-sig"))
        validate_json_schema(instance=approval, schema=schema)
        digest = hashlib.sha256(args.report.read_bytes()).hexdigest()
        sidecar_digest = hashlib.sha256(args.decisions_json.read_bytes()).hexdigest()
        if approval.get("stage") != "identification-review":
            raise ValueError("approval stage is not identification-review")
        if approval.get("status") != "approved":
            raise ValueError(f"identification review is not approved: {approval.get('status')}")
        if approval.get("source_report") != args.report.name:
            raise ValueError("approval source_report does not match the supplied report")
        if approval.get("source_report_sha256") != digest:
            raise ValueError("completed report changed after approval was created")
        if approval.get("source_sidecar") != args.decisions_json.name:
            raise ValueError("approval source_sidecar does not match the supplied decisions JSON")
        if approval.get("source_sidecar_sha256") != sidecar_digest:
            raise ValueError("identification decisions changed after approval was created")
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        print(f"GATE CLOSED: {exc}", file=sys.stderr)
        return 2
    print("GATE OPEN: valid identification-review approval")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
