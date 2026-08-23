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


#: A ``value_map[].from`` that reads as a raw code rather than as prose. ``from`` is
#: deliberately allowed to carry a written condition ("ISIC Rev.4 divisions 10-33"), so the
#: coverage check below has to be able to tell the two apart and decline on the prose.
CODE_TEXT = re.compile(r"^-?\d+(?:\.\d+)?$")


def declared_sources(row: dict[str, Any]) -> list[str]:
    """The raw variables a mapping row claims to build its target from."""
    value = row.get("sources")
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


def code_key(value: Any) -> str:
    """A raw value's comparison key. ``1``, ``1.0`` and ``"1"`` are the same raw code."""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (int, float)):
        return str(value)
    return str(value).strip()


def is_raw_code(value: Any, labels: dict[str, str]) -> bool:
    """True when ``value`` reads as a raw code, false when it reads as prose."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    text = str(value).strip()
    return bool(text) and (bool(CODE_TEXT.match(text)) or text in labels)


def note(report: dict[str, Any] | None, section: str, target: str, status: str, reason: str) -> None:
    """Record why a check ran, passed, or declined.

    Every skip in this file is written down. ``unmapped_raw_values`` acquired zero readers
    because nothing ever said out loud that it was not being read; a check that declines
    silently is indistinguishable from a check that passed.
    """
    if report is not None:
        report.setdefault(section, []).append(
            {"target": target, "status": status, "reason": reason}
        )


def source_value_labels(source_schema: dict[str, Any]) -> tuple[dict[str, dict[str, str]], set[str]]:
    """``{raw variable: value_labels}`` from the Step 1 source-data schema, plus the
    variable names two units disagree about (those are not evidence, so they are declined).
    """
    collected: dict[str, list[dict[str, str]]] = {}
    units = source_schema.get("units") if isinstance(source_schema, dict) else None
    for unit in units if isinstance(units, list) else []:
        variables = unit.get("variables") if isinstance(unit, dict) else None
        for variable in variables if isinstance(variables, list) else []:
            name = variable.get("name") if isinstance(variable, dict) else None
            if not isinstance(name, str) or not name:
                continue
            raw = variable.get("value_labels")
            labels = {str(key): str(value) for key, value in raw.items()} if isinstance(raw, dict) else {}
            collected.setdefault(name, []).append(labels)
    ambiguous = {name for name, seen in collected.items() if any(item != seen[0] for item in seen)}
    return {name: seen[0] for name, seen in collected.items() if name not in ambiguous}, ambiguous


def validate_derivations(
    rows: dict[str, dict[str, Any]], derivation_contract: dict[str, Any],
    report: dict[str, Any] | None = None,
) -> None:
    """W2-G: a derived target must not silently skip its consistency check.

    The check that ``industrycat10`` is built from ``industrycat_isic`` used to be skipped
    whenever either row declared ``sources: []``. Two different situations were hiding
    behind that one skip, and they are not the same claim:

    * **the parent is unbuilt too.** The survey carries no industry module at all, or codes
      only the one-digit grouping. Legitimate, and the repo's own correct fixture relies on
      it six times over (``industrycat10_2``, ``industrycat10_year``, ``industrycat10_2_year``,
      ``occup_2``, ``occup_year``, ``occup_2_year``). Measured: rejecting this shape rejects a
      correct mapping, so it stays a skip -- but a recorded one.
    * **the parent is populated and the child is not.** The mapping says in one row that the
      survey codes four-digit ISIC and in the next that nothing builds the one-digit grouping
      that is derived from it. That is self-contradictory, and it is now rejected.

    The empty mapping -- every target declared, nothing behind any of them -- is neither of
    those. Every pair takes the first exit, each one individually plausible, and the whole
    derivation contract evaporates. What distinguishes it from a real mapping is not visible
    in any single pair: it is that **no row anywhere names a source.** That is the last guard
    below, and it is what actually closes the hole.
    """
    skipped_unbuilt: list[str] = []
    for target, rule in derivation_contract.get("dependencies", {}).items():
        parent = rule.get("preferred_parent")
        row, parent_row = rows.get(target), rows.get(parent)
        if not row or not parent_row:
            note(report, "derivations", str(target), "not_applicable",
                 f"the mapping does not claim {target if not row else parent}")
            continue
        child_sources, parent_sources = declared_sources(row), declared_sources(parent_row)
        override = row.get("derivation_override")
        if override is not None:
            declared_parent = override.get("parent_target") if isinstance(override, dict) else None
            if declared_parent != parent:
                raise ValueError(
                    f"{target} carries a derivation_override attributed to parent_target "
                    f"{declared_parent!r}, but the canonical parent in the derivation contract "
                    f"is {parent!r}; an override must name the derivation it departs from"
                )
            note(report, "derivations", str(target), "overridden",
                 f"{override.get('reviewer')} approved departing from {parent}")
            continue
        if not parent_sources:
            if not child_sources:
                skipped_unbuilt.append(str(target))
                note(report, "derivations", str(target), "not_applicable",
                     f"neither {target} nor {parent} is built from any source")
            else:
                note(report, "derivations", str(target), "not_applicable",
                     f"{parent} is built from no source, so there is no populated canonical "
                     f"parent to derive from")
            continue
        if not child_sources:
            raise ValueError(
                f"{target} declares no sources while its canonical parent {parent} is built "
                f"from {', '.join(parent_sources)}; a derived target cannot be built from "
                f"nothing when the variable it is derived from is populated. Derive it from "
                f"{parent}, or attach a reviewer-attributed derivation_override"
            )
        if parent not in child_sources:
            raise ValueError(
                f"{target} must derive from populated canonical parent {parent}; "
                "add a reviewer-approved derivation_override to depart from it"
            )
        note(report, "derivations", str(target), "passed", f"derived from {parent}")

    if skipped_unbuilt and not any(declared_sources(row) for row in rows.values()):
        raise ValueError(
            "no variable in this mapping is built from any source, so every derivation "
            f"consistency check skipped for want of a populated parent "
            f"({', '.join(sorted(skipped_unbuilt))}); a mapping that builds nothing from "
            "anything is not a harmonization. Declare the raw variables behind the targets "
            "this survey actually carries"
        )


def validate_value_map_coverage(
    rows: dict[str, dict[str, Any]], source_schema: dict[str, Any] | None,
    report: dict[str, Any] | None = None,
) -> None:
    """W2-F: every raw code of a coded source must be accounted for.

    ``value_map.from`` was read by nothing and ``unmapped_raw_values`` had zero readers, so
    a raw code the mapping forgot became missing data with no trace. This does not assert
    that a recode is *correct* -- nothing here can. It asserts only that every code the
    Step 1 source-data schema recorded was *accounted for*, and accounting is always
    possible: list the code in ``unmapped_raw_values`` and it is reported rather than
    guessed. That unconditional escape hatch is what makes rejecting defensible.

    Narrow on purpose. It applies only to a target with exactly one source, where that
    source records value labels, and where the target's recode table is written in codes.
    ``industrycat10``'s ``from`` is the prose "ISIC Rev.4 divisions 10-33"; a coverage check
    that did not know the difference would reject the repo's own correct mapping. Every
    inapplicable target is recorded with its reason rather than passed in silence.

    Residual, stated rather than hidden: a target that declares no ``value_map`` at all is
    not checked. Coverage asks whether a recode table accounted for its source's codes, and
    there is no recode table to ask about; demanding one would newly reject every verbatim
    copy of a labelled raw variable.
    """
    if source_schema is None:
        note(report, "value_coverage", "*", "not_evaluated",
             "no --source-schema was supplied, so raw value coverage was not evaluated")
        return
    labels, ambiguous = source_value_labels(source_schema)
    for target, row in rows.items():
        sources = declared_sources(row)
        if len(sources) != 1:
            note(report, "value_coverage", target, "not_applicable",
                 f"{len(sources)} sources declared; coverage is only decidable against a "
                 "single coded source")
            continue
        source = sources[0]
        if source in ambiguous:
            note(report, "value_coverage", target, "not_applicable",
                 f"'{source}' carries different value labels in different source units")
            continue
        if source not in labels:
            note(report, "value_coverage", target, "not_applicable",
                 f"'{source}' is not a raw variable in the source-data schema")
            continue
        expected = labels[source]
        if not expected:
            note(report, "value_coverage", target, "not_applicable",
                 f"the source-data schema records no value labels for '{source}'")
            continue
        value_map = row.get("value_map") or []
        if not value_map:
            note(report, "value_coverage", target, "not_applicable",
                 f"no value_map, so this target is not a recode of '{source}'")
            continue
        prose = [
            entry.get("from") for entry in value_map
            if isinstance(entry, dict) and not is_raw_code(entry.get("from"), expected)
        ]
        if prose:
            note(report, "value_coverage", target, "not_applicable",
                 f"value_map.from is a written condition, not a raw code ({prose[0]!r}); "
                 "coverage against the source's codes is undecidable")
            continue
        covered = {code_key(entry.get("from")) for entry in value_map if isinstance(entry, dict)}
        unmapped = row.get("unmapped_raw_values")
        covered |= {code_key(item) for item in unmapped} if isinstance(unmapped, list) else set()
        uncovered = [code for code in expected if code_key(code) not in covered]
        if uncovered:
            raise ValueError(
                f"{target} does not account for every raw value of its source '{source}': "
                + ", ".join(f"{code} ({expected[code]!r})" for code in uncovered)
                + ". Map each one in value_map, or list it in unmapped_raw_values, where it "
                  "is reported rather than silently dropped to missing"
            )
        note(report, "value_coverage", target, "passed",
             f"all {len(expected)} raw codes of '{source}' are accounted for")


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
    *, source_schema: dict[str, Any] | None = None,
    report: dict[str, Any] | None = None,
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

    validate_derivations(rows, derivation_contract, report)
    validate_value_map_coverage(rows, source_schema, report)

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
    parser.add_argument(
        "--source-schema", type=Path,
        help="Step 1 source_data_schema.json. Without it the value-map coverage check is "
             "entirely inactive, which is also its kill switch.",
    )
    parser.add_argument(
        "--report", type=Path,
        help="Where to write the per-target derivation and value-coverage record, including "
             "every check that declined and why. Written whether the mapping is accepted or "
             "rejected.",
    )
    args = parser.parse_args()
    report: dict[str, Any] = {
        "schema_version": "gld-mapping-validation-report-1",
        "mapping": str(args.mapping_json),
        "source_schema": str(args.source_schema) if args.source_schema else None,
        "derivations": [],
        "value_coverage": [],
    }
    try:
        labels = template_target_labels(read_template(args.template_file, args.template_url)) if args.validate_target_labels else None
        mapping = load_object(args.mapping_json)
        source_schema = load_object(args.source_schema) if args.source_schema else None
        validate_mapping(
            mapping, load_object(args.schema), load_object(args.gld_schema),
            load_object(args.derivation_contract), args.require_complete, labels,
            source_schema=source_schema, report=report,
        )
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    finally:
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"OK: {args.mapping_json}")
    print(f"Mapped targets: {len(mapping['variables'])}")
    checked = sum(1 for item in report["value_coverage"] if item["status"] == "passed")
    print(f"Value-map coverage: {checked} target(s) checked against the source-data schema; "
          f"{len(report['value_coverage']) - checked} not applicable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
