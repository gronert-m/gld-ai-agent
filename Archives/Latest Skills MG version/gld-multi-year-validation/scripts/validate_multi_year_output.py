from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from jsonschema import validate


REQUIRED_OUTPUT_KEYS = {
    "manifest_csv", "checks_csv", "comparisons_csv", "findings_csv",
    "external_csv", "summary_json", "report_md", "workbook",
}
REQUIRED_SHEETS = {"wave_manifest", "checks", "comparisons", "findings", "external_access"}
EXPECTED_COLUMNS = {
    "manifest_csv": ["countrycode", "year", "survey_name", "wave_folder", "gld_root", "vermast", "veralt", "data_file", "load_status", "message"],
    "checks_csv": ["check_id", "family", "description", "status", "finding_count", "message"],
    "comparisons_csv": ["check_id", "variable", "universe", "year_from", "year_to", "year_gap", "category", "transition", "metric", "value_from", "value_to", "change_abs", "change_rel", "adaptive_score", "z_score", "status", "severity", "message"],
    "findings_csv": ["issue_id", "check_id", "variable", "severity", "year_from", "year_to", "category", "evidence", "likely_cause", "recommended_action", "human_response"],
    "external_csv": ["source", "series", "status", "detail", "url"],
}
ALLOWED_STATUSES = {"passed", "flagged", "not_applicable", "not_accessible", "failed"}


def validate_packet(summary_path: str | Path, schema_path: str | Path | None = None) -> dict:
    summary_file = Path(summary_path).resolve()
    payload = json.loads(summary_file.read_text(encoding="utf-8"))
    schema_file = Path(schema_path).resolve() if schema_path else Path(__file__).resolve().parents[1] / "references" / "multi_year_output.schema.json"
    schema = json.loads(schema_file.read_text(encoding="utf-8"))
    validate(instance=payload, schema=schema)
    missing_keys = REQUIRED_OUTPUT_KEYS - set(payload["outputs"])
    if missing_keys:
        raise ValueError(f"Summary omits required outputs: {sorted(missing_keys)}")
    missing_files = [key for key in REQUIRED_OUTPUT_KEYS if not Path(payload["outputs"][key]).is_file()]
    if missing_files:
        raise FileNotFoundError(f"Required output files are missing: {missing_files}")
    tables = {key: pd.read_csv(payload["outputs"][key]) for key in EXPECTED_COLUMNS}
    for key, expected in EXPECTED_COLUMNS.items():
        if list(tables[key].columns) != expected:
            raise ValueError(f"{key} columns do not match the output contract.")
    checks = tables["checks_csv"]
    if checks["check_id"].duplicated().any():
        raise ValueError("Checks.csv contains duplicate check_id values.")
    observed_statuses = set(checks["status"].dropna().astype(str))
    if not observed_statuses.issubset(ALLOWED_STATUSES):
        raise ValueError(f"Checks.csv contains invalid statuses: {sorted(observed_statuses - ALLOWED_STATUSES)}")
    failed = int((checks["status"] == "failed").sum())
    if bool(payload["execution_failed"]) != (failed > 0):
        raise ValueError("Summary execution_failed disagrees with Checks.csv.")
    if bool(payload["advance_to_next_step"]) == bool(payload["execution_failed"]):
        raise ValueError("advance_to_next_step must be the inverse of execution_failed.")
    if int(payload["check_count"]) != len(checks) or int(payload["finding_count"]) != len(tables["findings_csv"]):
        raise ValueError("Summary row counts disagree with the CSV tables.")
    with pd.ExcelFile(payload["outputs"]["workbook"]) as workbook:
        missing_sheets = REQUIRED_SHEETS - set(workbook.sheet_names)
        if missing_sheets:
            raise ValueError(f"Workbook omits required sheets: {sorted(missing_sheets)}")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate a Step 6 output packet.")
    parser.add_argument("summary_json")
    parser.add_argument("--schema")
    args = parser.parse_args()
    validate_packet(args.summary_json, args.schema)
    print("Step 6 output packet is valid.")


if __name__ == "__main__":
    main()
