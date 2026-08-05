#!/usr/bin/env python3
"""Build deterministic evidence for Step 4 prior-harmonization comparison."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from comparison_core import (
    AI_TARGETS,
    MANUAL_TARGETS,
    compare_code,
    compare_schema_projections,
    extract_tag_block,
    load_json,
    ordered_raw_variables,
    parse_survey_id,
    resolve_targets,
    select_prior_survey,
    source_signature,
)
from validate_comparison import validate as validate_comparison_payload

DEFAULT_ARCHIVE = Path(r"C:\Users\wb529026\WBG\GLD - GLD Files")


def find_exactly_one(root: Path, pattern: str, label: str, required: bool = True) -> Path | None:
    matches = sorted(root.glob(pattern), key=lambda path: str(path).lower()) if root.exists() else []
    if not matches and not required:
        return None
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {label} under {root}; found {len(matches)}")
    return matches[0]


def mapping_sources(mapping: dict[str, Any]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for row in mapping.get("variables", []):
        target = str(row.get("target", ""))
        sources = row.get("sources", [])
        if target:
            if not isinstance(sources, list):
                raise ValueError(f"mapping sources for {target} must be a list")
            result[target] = [str(value) for value in sources]
    return result


def education_target(decisions: dict[str, Any]) -> str | None:
    education = decisions.get("education", {})
    if isinstance(education, dict):
        value = education.get("highest_safe_target")
        if value in {"educat7", "educat5", "educat4"}:
            return value
        if value == "none":
            return None
        nested = education.get("decision")
        if isinstance(nested, dict) and nested.get("highest_safe_target") in {
            "educat7", "educat5", "educat4"
        }:
            return nested["highest_safe_target"]
        if isinstance(nested, dict) and nested.get("highest_safe_target") == "none":
            return None
    raise ValueError("Identification decisions do not define a usable highest_safe_target")


def locate_archive_version(archive_root: Path, prior: dict[str, Any]) -> tuple[Path, Path]:
    group = archive_root / prior["countrycode"] / prior["survey_id"]
    if not group.exists():
        raise ValueError(f"Previous survey archive folder not found: {group}")
    altered = find_exactly_one(
        group, f"*_{prior['version']}", "previous altered GLD folder", required=True
    )
    master_suffix = f"_V{prior['vermast']:02d}_M"
    masters = [
        path for path in group.iterdir()
        if path.is_dir() and path.name.lower().endswith(master_suffix.lower())
        and "_a_gld" not in path.name.lower()
    ]
    if len(masters) != 1:
        raise ValueError(f"Expected one previous master folder ending {master_suffix}; found {len(masters)}")
    return masters[0], altered


def rscript_path(explicit: str | None) -> str:
    if explicit:
        return explicit
    found = shutil.which("Rscript")
    if found:
        return found
    windows = Path(r"C:\Program Files\R\R-4.4.0\bin\x64\Rscript.exe")
    if windows.exists():
        return str(windows)
    raise ValueError("Rscript is required to read prior .dta variable inventories")


def prior_raw_orders(master: Path, helper: Path, rscript: str | None) -> list[list[str]]:
    data_root = master / "Data" / "Stata"
    files = sorted(data_root.rglob("*"), key=lambda path: str(path).lower()) if data_root.exists() else []
    orders: list[list[str]] = []
    for path in files:
        if not path.is_file():
            continue
        if path.suffix.lower() == ".dta":
            result = subprocess.run(
                [rscript_path(rscript), str(helper), str(path)],
                check=True, capture_output=True, text=True,
            )
            names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            if names:
                orders.append(names)
        elif path.suffix.lower() == ".csv":
            with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
                orders.append(next(csv.reader(handle), []))
    if not orders:
        raise ValueError(f"No readable prior raw data inventories found under {data_root}")
    return orders


def known_gld_targets(schema_path: Path) -> set[str]:
    schema = load_json(schema_path)
    variables = schema.get("variables", {})
    return set(variables) if isinstance(variables, dict) else set()


def block_files(programs: Path) -> list[Path]:
    files = sorted(programs.glob("*.do"), key=lambda path: str(path).lower())
    if not files:
        raise ValueError(f"No Stata programs found under {programs}")
    return files


def compact_source_note(signature: dict[str, Any]) -> str:
    if signature["same"]:
        return "Same raw-source signature."
    parts = []
    if signature["missing_in_prior"]:
        parts.append("current sources absent from prior: " + ", ".join(signature["missing_in_prior"]))
    if signature["additional_in_prior"]:
        parts.append("additional prior sources: " + ", ".join(signature["additional_in_prior"]))
    return "; ".join(parts) + "."


def write_report(payload: dict[str, Any], path: Path) -> None:
    current = payload["current_survey"]["id"]
    prior = payload.get("prior_survey")
    lines = ["# Prior Harmonization Comparison", ""]
    if payload["status"] == "no_prior":
        lines.extend([
            f"Current survey: `{current}`.",
            "",
            "No surveys found within the six-year comparison window.",
        ])
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return
    classification = "AI-assisted" if payload["prior_kind"] == "ai_assisted" else "manual"
    lines.extend([
        f"Current survey: `{current}`.",
        f"Comparison survey: `{prior['survey_id']}` ({prior['version']}).",
        "It was selected as the most recent survey within the six-year comparison window.",
        f"The previous harmonization was classified as **{classification}**.",
        f"Questionnaire status: **{payload['questionnaire_status']}**.",
        "",
    ])
    if payload["questionnaire_status"] == "changed":
        lines.extend(["| Variable | Note |", "| --- | --- |"])
        for item in payload["comparisons"]:
            lines.append(f"| `{item['target']}` | {compact_source_note(item['source_signature'])} |")
    else:
        lines.extend(["| Variable | Same | Note |", "| --- | --- | --- |"])
        for item in payload["comparisons"]:
            same = "Yes" if item["code_comparison"]["same"] else "No"
            note = "" if same == "Yes" else "Normalized executable code differs; explain from evidence and context."
            lines.append(f"| `{item['target']}` | {same} | {note} |")
    lines.extend([
        "",
        "## Assessment sources",
        "",
        f"- Previous documentation: `{payload['inputs']['previous_documentation']}`",
        "- Country Survey Details: live GLD `main` branch; see downloaded context manifest.",
        "",
        "_The comparison evidence is deterministic. Explanatory notes are completed by the Step 4 AI assessment._",
    ])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def no_prior_payload(current: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "gld-prior-comparison-draft-1",
        "status": "no_prior",
        "current_survey": current,
        "prior_survey": None,
        "prior_kind": None,
        "questionnaire_status": "not_applicable",
        "questionnaire_evidence": {},
        "comparisons": [],
        "inputs": {},
        "user_review_items": [],
    }


def run(args: argparse.Namespace) -> tuple[dict[str, Any], Path, Path]:
    current = parse_survey_id(args.current_survey_id)
    current_gld_root = args.current_gld_root.resolve()
    corpus_root = (args.corpus_root or current_gld_root.parents[2]).resolve()
    prior = select_prior_survey(corpus_root, current)
    out_dir = args.out_dir or args.current_gld_root / "Work" / "4 - Prior Harmonization Comparison"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{args.current_survey_id}_Prior_Harmonization_Comparison"
    json_path, report_path = out_dir / f"{stem}.json", out_dir / f"{stem}.md"
    if prior is None:
        payload = no_prior_payload(current)
        validate_comparison_payload(payload, require_assessment=False)
        json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        write_report(payload, report_path)
        return payload, report_path, json_path

    current_schema_path = find_exactly_one(
        args.current_gld_root / "Work" / "1 - Metadata Comparison",
        "*_source_data_schema.json", "current source schema",
    )
    current_mapping_path = find_exactly_one(
        args.current_gld_root / "Work" / "3 - Harmonization",
        "*_mapping.json", "current mapping",
    )
    decisions_path = find_exactly_one(
        args.current_gld_root / "Work" / "2 - Identification",
        "*_Identification_Decisions.json", "current identification decisions",
    )
    current_schema = load_json(current_schema_path)
    current_mapping = load_json(current_mapping_path)
    decisions = load_json(decisions_path)
    education = education_target(decisions)
    sources = mapping_sources(current_mapping)
    current_orders = [ordered_raw_variables(current_schema)]
    known_targets = known_gld_targets(args.gld_schema)
    current_programs = block_files(args.current_gld_root / "Programs")
    previous_programs = block_files(prior["version_dir"] / "Programs")

    previous_master, previous_altered = locate_archive_version(args.archive_root, prior)
    previous_schema_path = find_exactly_one(
        previous_altered / "Work" / "1 - Metadata Comparison",
        "*_source_data_schema.json", "previous source schema", required=False,
    )
    previous_documentation = previous_master / "Doc"
    if not previous_documentation.is_dir():
        raise ValueError(f"Previous survey documentation folder not found: {previous_documentation}")
    previous_schema = load_json(previous_schema_path) if previous_schema_path else None
    if previous_schema:
        previous_orders = [ordered_raw_variables(previous_schema)]
        prior_kind = "ai_assisted"
        schema_evidence = compare_schema_projections(previous_schema, current_schema)
        questionnaire_status = "unchanged" if schema_evidence["same"] else "changed"
        questionnaire_evidence: dict[str, Any] = {
            "method": "projected_source_schema",
            **schema_evidence,
        }
        targets = resolve_targets(AI_TARGETS, education)
    else:
        previous_orders = prior_raw_orders(
            previous_master,
            Path(__file__).with_name("extract_dta_varnames.R"),
            args.rscript,
        )
        prior_kind = "manual"
        targets = resolve_targets(MANUAL_TARGETS, education)
        sentinel_results = []
        for target in targets:
            if target not in sources:
                raise ValueError(f"Current mapping has no source record for {target}")
            prior_block = extract_tag_block(previous_programs, target)
            signature = source_signature(
                sources[target], prior_block["block"],
                current_orders + previous_orders, known_targets,
            )
            sentinel_results.append({"target": target, **signature})
        questionnaire_status = (
            "unchanged" if all(item["same"] for item in sentinel_results) else "changed"
        )
        questionnaire_evidence = {
            "method": "manual_source_signature",
            "sentinels": sentinel_results,
        }

    comparisons = []
    for target in targets:
        if target not in sources:
            raise ValueError(f"Current mapping has no source record for {target}")
        current_block = extract_tag_block(current_programs, target)
        previous_block = extract_tag_block(previous_programs, target)
        signature = source_signature(
            sources[target], previous_block["block"],
            current_orders + previous_orders, known_targets,
        )
        item: dict[str, Any] = {
            "target": target,
            "current_program": current_block["path"].name,
            "previous_program": previous_block["path"].name,
            "source_signature": signature,
        }
        if questionnaire_status == "unchanged":
            item["code_comparison"] = compare_code(
                previous_block["block"], current_block["block"]
            )
        comparisons.append(item)

    serial_prior = {
        key: value for key, value in prior.items()
        if key not in {"group_dir", "version_dir"}
    }
    payload = {
        "schema_version": "gld-prior-comparison-draft-1",
        "status": "compared",
        "current_survey": current,
        "prior_survey": serial_prior,
        "prior_kind": prior_kind,
        "questionnaire_status": questionnaire_status,
        "questionnaire_evidence": questionnaire_evidence,
        "comparisons": comparisons,
        "inputs": {
            "current_source_schema": str(current_schema_path),
            "previous_source_schema": str(previous_schema_path) if previous_schema_path else None,
            "current_mapping": str(current_mapping_path),
            "current_identification_decisions": str(decisions_path),
            "previous_documentation": str(previous_documentation),
            "corpus_root": str(args.corpus_root),
            "archive_root": str(args.archive_root),
        },
        "user_review_items": [],
    }
    validate_comparison_payload(payload, require_assessment=False)
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_report(payload, report_path)
    return payload, report_path, json_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare current GLD harmonization with canonical prior")
    parser.add_argument("--current-survey-id", required=True)
    parser.add_argument("--current-gld-root", required=True, type=Path)
    parser.add_argument(
        "--corpus-root", type=Path, default=None,
        help=(
            "Folder whose immediate children are COUNTRYCODE folders (e.g. the parent of "
            "'ZAF/'). Defaults to current-gld-root's great-grandparent "
            "(CORPUS/COUNTRY/COUNTRY_YYYY_Survey/COUNTRY_YYYY_Survey_V##_M_V##_A_GLD)."
        ),
    )
    parser.add_argument("--archive-root", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument(
        "--gld-schema", type=Path,
        default=Path(__file__).resolve().parents[2] / "gld-schema" / "gld_schema_seed.yaml",
    )
    parser.add_argument("--rscript", help="Optional explicit Rscript executable")
    return parser.parse_args()


def main() -> int:
    try:
        payload, report, sidecar = run(parse_args())
    except (OSError, json.JSONDecodeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {report}")
    print(f"Wrote {sidecar}")
    if payload["status"] == "no_prior":
        print("No surveys found within the comparison window.")
    else:
        print(f"Questionnaire status: {payload['questionnaire_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
