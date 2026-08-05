from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from gld_multi_year.checks import (
    COMPARISON_COLUMNS,
    FINDING_COLUMNS,
    check_advisory,
    check_availability,
    check_category_shares,
    check_wages,
)
from gld_multi_year.external import fetch_world_bank_cpi
from gld_multi_year.io import (
    SeriesIdentity,
    discover_wave_manifest,
    load_waves,
    parse_identity,
    require_step5_approval,
)


MANIFEST_COLUMNS = [
    "countrycode", "year", "survey_name", "wave_folder", "gld_root", "vermast",
    "veralt", "data_file", "load_status", "message",
]
CHECK_COLUMNS = ["check_id", "family", "description", "status", "finding_count", "message"]
EXTERNAL_COLUMNS = ["source", "series", "status", "detail", "url"]


def _frame(rows: list[dict[str, Any]], columns: list[str]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    for column in columns:
        if column not in frame.columns:
            frame[column] = pd.Series(dtype="object")
    return frame[columns]


def _atomic_text(path: Path, content: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def _atomic_csv(frame: pd.DataFrame, path: Path) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False)
    temporary.replace(path)


def _paths(identity: SeriesIdentity) -> dict[str, Path]:
    work = identity.current_gld_root / "Work" / "6 - Multi Year Validation"
    work.mkdir(parents=True, exist_ok=True)
    stem = f"{identity.prefix}_Multi_Year_Validation"
    return {
        "manifest_csv": work / f"{stem}_Wave_Manifest.csv",
        "checks_csv": work / f"{stem}_Checks.csv",
        "comparisons_csv": work / f"{stem}_Comparisons.csv",
        "findings_csv": work / f"{stem}_Findings.csv",
        "external_csv": work / f"{stem}_External_Access.csv",
        "summary_json": work / f"{stem}_Summary.json",
        "report_md": work / f"{stem}_Report.md",
        "workbook": work / f"{stem}.xlsx",
    }


def _safe(
    check_ids: list[str], function: Callable[[], tuple[list[dict[str, Any]], list[dict[str, Any]]]],
    comparisons: list[dict[str, Any]], findings: list[dict[str, Any]], failures: dict[str, str],
) -> None:
    try:
        result_rows, finding_rows = function()
        comparisons.extend(result_rows)
        findings.extend(finding_rows)
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        for check_id in check_ids:
            failures[check_id] = message


def _assign_issue_ids(findings: list[dict[str, Any]], prefix: str) -> None:
    findings.sort(key=lambda row: (
        str(row.get("check_id", "")), int(row.get("year_from") or -1),
        int(row.get("year_to") or -1), str(row.get("variable", "")), str(row.get("category", "")),
    ))
    for index, finding in enumerate(findings, start=1):
        finding["issue_id"] = f"{prefix}_ISS{index:04d}"


def _check_ledger(
    rules: dict[str, Any], comparisons: list[dict[str, Any]], findings: list[dict[str, Any]],
    failures: dict[str, str], explicit: dict[str, tuple[str, str]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rule in rules["checks"]:
        check_id = str(rule["check_id"])
        related = [row for row in comparisons if row.get("check_id") == check_id]
        matched_findings = [row for row in findings if row.get("check_id") == check_id]
        if check_id in failures:
            status, message = "failed", failures[check_id]
        elif check_id in explicit:
            status, message = explicit[check_id]
        elif any(row.get("status") == "flagged" for row in related):
            status, message = "flagged", matched_findings[0]["evidence"] if matched_findings else "One or more comparisons were flagged."
        elif related and all(row.get("status") == "not_accessible" for row in related):
            status, message = "not_accessible", "A required external dependency was unavailable."
        elif related and all(row.get("status") == "not_applicable" for row in related):
            status, message = "not_applicable", "The check was not applicable to the available waves."
        elif related:
            status, message = "passed", "The check completed without a finding."
        else:
            status, message = "not_applicable", "No eligible adjacent-wave comparison was available."
        rows.append({
            "check_id": check_id, "family": rule["family"], "description": rule["description"],
            "status": status, "finding_count": len(matched_findings), "message": message,
        })
    return rows


def _report(summary: dict[str, Any], checks: pd.DataFrame, findings: pd.DataFrame, manifest: pd.DataFrame) -> str:
    series = summary["series"]
    lines = [
        "# GLD Multi-Year Validation Report", "", "## Run outcome", "",
        f"- Status: `{summary['status']}`",
        f"- Advance to next orchestrated step: `{'yes' if summary['advance_to_next_step'] else 'no'}`",
        f"- Series: `{series['countrycode']}_YYYY_{series['survey_name']}`",
        f"- Current wave: `{series['countrycode']}_{series['current_year']}_{series['survey_name']}`",
        f"- Loaded waves: {summary['loaded_wave_count']} of {summary['wave_count']}",
        f"- Findings: {summary['finding_count']}", "", "## Check status summary", "",
        "| Status | Count |", "|---|---:|",
    ]
    for status in ["passed", "flagged", "not_applicable", "not_accessible", "failed"]:
        lines.append(f"| {status} | {summary['status_counts'].get(status, 0)} |")
    failed = checks.loc[checks["status"] == "failed"]
    if not failed.empty:
        lines.extend(["", "## Execution failures", "", "| Check | Message |", "|---|---|"])
        for row in failed.to_dict("records"):
            message = str(row["message"]).replace("|", "\\|")
            lines.append(f"| `{row['check_id']}` | {message} |")
    lines.extend(["", "## Wave manifest", "", "| Year | Version | Load status | Message |", "|---:|---|---|---|"])
    for row in manifest.to_dict("records"):
        version = f"V{int(row['vermast']):02d}/V{int(row['veralt']):02d}" if pd.notna(row["vermast"]) else "unavailable"
        message = str(row["message"]).replace("|", "\\|")
        lines.append(f"| {row['year']} | {version} | {row['load_status']} | {message} |")
    lines.extend(["", "## Analytical findings", ""])
    if findings.empty:
        lines.append("No analytical findings were recorded.")
    else:
        lines.extend(["| Issue | Check | Years | Variable | Severity | Evidence |", "|---|---|---|---|---|---|"])
        for row in findings.to_dict("records"):
            years = f"{row['year_from']}–{row['year_to']}" if pd.notna(row["year_from"]) else str(row["year_to"])
            evidence = str(row["evidence"]).replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{row['issue_id']}` | `{row['check_id']}` | {years} | `{row['variable']}` | {row['severity']} | {evidence} |")
    lines.extend(["", "## Output inventory", ""])
    for label, path in summary["outputs"].items():
        lines.append(f"- {label}: `{path}`")
    lines.append("")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> dict[str, Any]:
    rules_path = Path(args.rules).resolve()
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    identity = parse_identity(args.current_gld_root, args.series_root)
    paths = _paths(identity)
    failures: dict[str, str] = {}
    explicit: dict[str, tuple[str, str]] = {}
    comparisons: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    external_events: list[dict[str, Any]] = []
    manifest: list[dict[str, Any]] = []
    waves: dict[int, pd.DataFrame] = {}
    eligible_pairs: list[tuple[int, int]] = []

    try:
        step5_summary = require_step5_approval(identity, args.step5_summary)
        explicit["step5_gate"] = ("passed", f"Approved by {step5_summary}.")
    except Exception as exc:
        failures["step5_gate"] = f"{type(exc).__name__}: {exc}"

    if "step5_gate" not in failures:
        try:
            manifest = discover_wave_manifest(identity)
            explicit["series_discovery"] = ("passed", f"Discovered {len(manifest)} exact series wave folders.")
        except Exception as exc:
            failures["series_discovery"] = f"{type(exc).__name__}: {exc}"

    if manifest:
        waves = load_waves(manifest, int(rules["age_min"]), int(rules["age_max"]))
        eligible_pairs = [
            (int(left["year"]), int(right["year"]))
            for left, right in zip(manifest[:-1], manifest[1:])
            if left["load_status"] == "loaded" and right["load_status"] == "loaded"
        ]
        failed_rows = [row for row in manifest if row["load_status"] == "failed"]
        if failed_rows:
            failures["wave_loading"] = "; ".join(f"{row['year']}: {row['message']}" for row in failed_rows)
        else:
            explicit["wave_loading"] = ("passed", f"Loaded {len(waves)} canonical local harmonized waves.")

    if waves:
        _safe(
            ["variable_availability_continuity"],
            lambda: check_availability(waves, list(rules["availability_variables"]), eligible_pairs),
            comparisons, findings, failures,
        )
        _safe(
            ["category_share_stability"],
            lambda: check_category_shares(waves, list(rules["category_variables"]), dict(rules["universe"]), dict(rules["category_thresholds"]), eligible_pairs),
            comparisons, findings, failures,
        )
        _safe(
            ["education_continuity", "agriculture_continuity", "education_agriculture_joint_shift"],
            lambda: check_advisory(waves, list(rules["education_hierarchy"]), list(rules["agriculture_hierarchy"]), dict(rules["advisory_thresholds"]), eligible_pairs),
            comparisons, findings, failures,
        )

        has_wage_inputs = any({"empstat", "wage_no_compen", "unitwage", "whours", "weight"}.issubset(frame.columns) for frame in waves.values())
        if len(waves) >= 2 and has_wage_inputs:
            cpi, event = fetch_world_bank_cpi(identity.countrycode, timeout=float(args.external_timeout))
            external_events.append(event)
            explicit["external_cpi_access"] = (
                ("passed", event["detail"]) if event["status"] == "passed" else ("not_accessible", event["detail"])
            )
        else:
            cpi = {}
            explicit["external_cpi_access"] = ("not_applicable", "Fewer than two wage-comparable waves were available.")
        _safe(
            ["wage_sample_coverage", "wage_distribution_stability"],
            lambda: check_wages(waves, cpi, bool(cpi), dict(rules["wage_thresholds"]), eligible_pairs),
            comparisons, findings, failures,
        )

    _assign_issue_ids(findings, identity.prefix)
    manifest_df = _frame(manifest, MANIFEST_COLUMNS)
    comparisons_df = _frame(comparisons, COMPARISON_COLUMNS)
    findings_df = _frame(findings, FINDING_COLUMNS)
    external_df = _frame(external_events, EXTERNAL_COLUMNS)

    explicit["required_outputs"] = ("passed", "All required outputs were created.")
    checks = _check_ledger(rules, comparisons, findings, failures, explicit)
    checks_df = _frame(checks, CHECK_COLUMNS)

    workbook_written = False
    try:
        temporary = paths["workbook"].with_name(paths["workbook"].stem + ".tmp.xlsx")
        with pd.ExcelWriter(temporary, engine="openpyxl") as writer:
            manifest_df.to_excel(writer, index=False, sheet_name="wave_manifest")
            checks_df.to_excel(writer, index=False, sheet_name="checks")
            comparisons_df.to_excel(writer, index=False, sheet_name="comparisons")
            findings_df.to_excel(writer, index=False, sheet_name="findings")
            external_df.to_excel(writer, index=False, sheet_name="external_access")
        temporary.replace(paths["workbook"])
        workbook_written = True
    except Exception as exc:
        failures["required_outputs"] = f"{type(exc).__name__}: {exc}"
        explicit.pop("required_outputs", None)
        checks = _check_ledger(rules, comparisons, findings, failures, explicit)
        checks_df = _frame(checks, CHECK_COLUMNS)

    _atomic_csv(manifest_df, paths["manifest_csv"])
    _atomic_csv(checks_df, paths["checks_csv"])
    _atomic_csv(comparisons_df, paths["comparisons_csv"])
    _atomic_csv(findings_df, paths["findings_csv"])
    _atomic_csv(external_df, paths["external_csv"])

    status_counts = dict(Counter(str(row["status"]) for row in checks))
    execution_failed = status_counts.get("failed", 0) > 0
    summary = {
        "schema_version": "gld-multi-year-validation-output-1.0",
        "status": "completed_with_execution_failure" if execution_failed else "completed_with_findings" if findings else "completed",
        "advance_to_next_step": not execution_failed,
        "execution_failed": execution_failed,
        "series": {
            "countrycode": identity.countrycode, "survey_name": identity.survey_name,
            "current_year": identity.current_year, "series_root": str(identity.series_root),
            "current_gld_root": str(identity.current_gld_root),
        },
        "rules_schema_version": rules.get("schema_version"),
        "status_counts": status_counts,
        "finding_count": len(findings), "check_count": len(checks),
        "wave_count": len(manifest), "loaded_wave_count": len(waves),
        "execution_failures": failures,
        "outputs": {
            key: str(path) for key, path in paths.items()
            if (key == "workbook" and workbook_written)
            or (key != "workbook" and (path.exists() or key in {"summary_json", "report_md"}))
        },
    }
    _atomic_text(paths["summary_json"], json.dumps(summary, indent=2, default=str) + "\n")
    _atomic_text(paths["report_md"], _report(summary, checks_df, findings_df, manifest_df))
    return summary


def build_parser() -> argparse.ArgumentParser:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Run deterministic GLD multi-year validation.")
    parser.add_argument("--current-gld-root", required=True, help="Current CCC_YYYY_Survey_V##_M_V##_A_GLD root.")
    parser.add_argument("--series-root", help="Optional root containing sibling CCC_YYYY_SurveyName folders.")
    parser.add_argument("--step5-summary", help="Optional explicit Step 5 Summary.json path.")
    parser.add_argument("--rules", default=str(root / "references" / "multi_year_rules.json"))
    parser.add_argument("--external-timeout", type=float, default=20.0)
    return parser


def main() -> None:
    summary = run(build_parser().parse_args())
    print(json.dumps(summary, indent=2))
    if summary["execution_failed"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
