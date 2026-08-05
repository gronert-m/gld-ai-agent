#!/usr/bin/env python3
"""Assemble a Step 3 candidate program from the official GLD template."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from template_program import (
    DEFAULT_TEMPLATE_URL,
    ContractError,
    assemble_template,
    editable_targets,
    fetch_template,
    immutable_targets,
    load_json,
    preamble_field_names,
    sha256_json,
    sha256_text,
    validate_tag_structure,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--template-url", default=DEFAULT_TEMPLATE_URL)
    parser.add_argument("--template-file", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = load_json(args.payload)
        template, template_meta = fetch_template(args.template_url, args.template_file)
        candidate = assemble_template(template, payload)
        tags = validate_tag_structure(candidate)
        if not tags["passed"]:
            raise ContractError("Assembled tag structure is invalid")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(candidate)
        manifest = {
            "schema_version": "gld-harmonization-assembly-draft-1",
            "status": "assembled",
            "survey": payload["survey"],
            "template": template_meta,
            "payload": {
                "path": str(args.payload.resolve()),
                "sha256": sha256_json(payload),
            },
            "candidate": {
                "path": str(args.out.resolve()),
                "sha256": sha256_text(candidate),
            },
            "populated_targets": [row["target"] for row in payload["blocks"]],
            "editable_allowlist": sorted(
                editable_targets(template, payload["education_target"])
            ),
            "immutable_targets": sorted(
                set(tags["ordinary_order"])
                & immutable_targets(payload["education_target"])
            ),
            "editable_header_fields": sorted(
                preamble_field_names(template) - {"Version Control"}
            ),
            "ordinary_tag_order": tags["ordinary_order"],
        }
        with args.manifest.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        print(f"Assembled candidate: {args.out}")
        return 0
    except (ContractError, OSError, json.JSONDecodeError) as exc:
        print(f"ASSEMBLY FAILED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
