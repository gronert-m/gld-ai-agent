#!/usr/bin/env python3
"""Validate Step 3 decision lineage, canonical labels, and derivations."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator

TEMPLATE_URL = (
    "https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/"
    "Support/C%20-%20Templates/GLD_Harmonization_Template.do"
)
TEMPLATE_DERIVED_TARGETS = {
    "educat5", "educat4", "industrycat4", "industrycat4_2",
    "industrycat4_year", "industrycat4_2_year", "occup_skill",
    "occup_skill_2", "occup_skill_year", "occup_skill_2_year", "laborincome",
}


def load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def normalize_label(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def template_target_labels(text: str) -> dict[str, dict[str, str]]:
    labels: dict[str, dict[str, str]] = {}
    block_re = re.compile(
        r"^\s*\*<_(?P<target>[^%][^>]*)_>.*?^\s*\*</_(?P=target)_>",
        re.MULTILINE | re.DOTALL,
    )
    definition_re = re.compile(r"^\s*(?:la(?:bel)?\s+de(?:fine)?)\s+(\w+)\s+(.+)$", re.MULTILINE)
    pair_re = re.compile(r"(?<!\S)(-?\d+)\s+\"([^\"]+)\"")
    values_re = re.compile(r"^\s*(?:la(?:bel)?\s+values?)\s+(\w+)\s+(\w+)\s*$", re.MULTILINE)
    for match in block_re.finditer(text.replace("\r\n", "\n").replace("\r", "\n")):
        target, body = match.group("target"), match.group(0)
        definitions = {name: dict(pair_re.findall(values)) for name, values in definition_re.findall(body)}
        for variable, label_name in values_re.findall(body):
            if variable == target and label_name in definitions:
                labels[target] = definitions[label_name]
    return labels


def read_template(template_file: Path | None, template_url: str) -> str:
    if template_file:
        return template_file.read_text(encoding="utf-8-sig")
    request = urllib.request.Request(template_url, headers={"User-Agent": "gld-step3-mapping-validator"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8-sig")


def validate_mapping(
    mapping: dict[str, Any], mapping_schema: dict[str, Any],
    target_schema: dict[str, Any], derivation_contract: dict[str, Any],
    require_complete: bool, canonical_labels: dict[str, dict[str, str]] | None = None,
) -> None:
    errors = sorted(Draft7Validator(mapping_schema).iter_errors(mapping), key=lambda error: list(error.path))
    if errors:
        rendered = "; ".join(
            f"{'.'.join(str(part) for part in error.path) or 'root'}: {error.message}"
            for error in errors
        )
        raise ValueError(f"mapping schema validation failed: {rendered}")

    rows = {row["target"]: row for row in mapping["variables"]}
    targets = list(rows)
    if len(targets) != len(mapping["variables"]):
        raise ValueError("mapping contains duplicate target variables")
    known = set(target_schema.get("variables", {}))
    unknown = sorted(set(targets) - known)
    if unknown:
        raise ValueError(f"mapping contains targets outside gld-schema: {', '.join(unknown)}")

    review_targets = {str(item.get("target", "")) for item in mapping["user_review_items"] if isinstance(item, dict)}
    unknown_review_targets = sorted(review_targets - set(targets))
    if unknown_review_targets:
        raise ValueError("user_review_items refer to unmapped targets: " + ", ".join(unknown_review_targets))
    unreviewed_low = sorted(row["target"] for row in mapping["variables"] if row["confidence"] == "low" and row["target"] not in review_targets)
    if unreviewed_low:
        raise ValueError("low-confidence targets lack user_review_items: " + ", ".join(unreviewed_low))

    for target, rule in derivation_contract.get("dependencies", {}).items():
        row, parent = rows.get(target), rule.get("preferred_parent")
        parent_row = rows.get(parent)
        if not row or not parent_row or not parent_row.get("sources") or not row.get("sources"):
            continue
        if parent not in row["sources"] and not row.get("derivation_override"):
            raise ValueError(f"{target} must derive from populated canonical parent {parent}; add a reviewer-approved derivation_override to depart from it")

    if canonical_labels is not None:
        for target, row in rows.items():
            expected = canonical_labels.get(target)
            for value in row.get("value_map", []):
                code = str(value["to"])
                if expected and code in expected and normalize_label(value["target_label"]) != normalize_label(expected[code]):
                    raise ValueError(
                        f"{target} target label for code {code!r} is {value['target_label']!r}; "
                        f"current template defines {expected[code]!r}"
                    )

    if require_complete:
        order = target_schema.get("variable_order") or list(target_schema.get("variables", {}))
        required_order = [str(target) for target in order if str(target) not in TEMPLATE_DERIVED_TARGETS]
        missing = sorted(set(required_order) - set(targets))
        if missing:
            raise ValueError("mapping is incomplete for agent-owned GLD targets: " + ", ".join(missing))
        forbidden = sorted(set(targets) & TEMPLATE_DERIVED_TARGETS)
        if forbidden:
            raise ValueError("mapping contains template-derived targets: " + ", ".join(forbidden))
        if targets != required_order:
            raise ValueError("mapping variables are not in canonical gld-schema order")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping_json", type=Path)
    parser.add_argument("--schema", type=Path, default=Path(__file__).resolve().parents[1] / "references" / "mapping.schema.json")
    parser.add_argument("--gld-schema", type=Path, default=Path(__file__).resolve().parents[2] / "gld-schema" / "gld_schema_seed.yaml")
    parser.add_argument("--derivation-contract", type=Path, default=Path(__file__).resolve().parents[1] / "references" / "derivation_contract.json")
    parser.add_argument("--template-file", type=Path)
    parser.add_argument("--template-url", default=TEMPLATE_URL)
    parser.add_argument("--validate-target-labels", action="store_true")
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    try:
        labels = template_target_labels(read_template(args.template_file, args.template_url)) if args.validate_target_labels else None
        mapping = load_object(args.mapping_json)
        validate_mapping(mapping, load_object(args.schema), load_object(args.gld_schema), load_object(args.derivation_contract), args.require_complete, labels)
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"OK: {args.mapping_json}")
    print(f"Mapped targets: {len(mapping['variables'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
