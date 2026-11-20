from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .common import atomic_json, atomic_text, load_json


def _csv_findings(summary: dict[str, Any]) -> list[dict[str, Any]]:
    outputs = summary.get("outputs", {})
    candidate = outputs.get("findings_csv")
    if not candidate or not Path(candidate).is_file():
        return []
    return pd.read_csv(candidate).fillna("").to_dict("records")


def consolidate_findings(stages: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    step3 = stages.get("step3", {})
    for item in step3.get("findings", []):
        findings.append({
            "source_step": 3, "source_id": str(item.get("target", "mapping")),
            "severity": "warning", "topic": str(item.get("target", "Harmonization decision")),
            "evidence": str(item.get("issue", "Unresolved Step 3 issue.")), "recommended_action": "Review the Step 3 mapping and production program.",
        })
    step4 = stages.get("step4", {})
    comparison_path = step4.get("outputs", {}).get("comparison_json")
    if comparison_path and Path(comparison_path).is_file():
        comparison = load_json(Path(comparison_path))
        notes = comparison.get("assessment", {}).get("notes", {})
        for item in comparison.get("comparisons", []):
            target = str(item.get("target", ""))
            include = comparison.get("questionnaire_status") == "changed" or not item.get("code_comparison", {}).get("same", True)
            if include:
                findings.append({
                    "source_step": 4, "source_id": target, "severity": "warning",
                    "topic": target, "evidence": str(notes.get(target, "Prior harmonization evidence differs.")),
                    "recommended_action": "Review the Step 4 evidence and explanatory note.",
                })
    for step_key, step_number in [("step5", 5), ("step6", 6)]:
        for item in _csv_findings(stages.get(step_key, {})):
            findings.append({
                "source_step": step_number,
                "source_id": str(item.get("issue_id") or item.get("check_id") or "finding"),
                "severity": str(item.get("severity", "warning")),
                "topic": str(item.get("variable") or item.get("check_id") or "Validation finding"),
                "evidence": str(item.get("evidence") or item.get("message") or "Validation finding."),
                "recommended_action": str(item.get("recommended_action") or "Review the detailed stage output."),
            })
    findings.sort(key=lambda row: (int(row["source_step"]), row["source_id"], row["topic"], row["evidence"]))
    for index, item in enumerate(findings, start=1):
        item["review_id"] = f"FINAL-{index:03d}"
        item["human_decision"] = ""
        item["human_explanation"] = ""
    return findings


def _markdown(summary: dict[str, Any], findings: list[dict[str, Any]]) -> str:
    survey = summary["survey"]
    lines = [
        "# GLD Harmonization and Validation Review", "",
        f"Survey: `{survey['countrycode']}_{survey['year']}_{survey['survey']}`", "",
        "## Pipeline outcome", "",
        f"- Status: `{summary['status']}`",
        f"- Execution failure: `{'yes' if summary['execution_failed'] else 'no'}`",
        f"- Consolidated findings: {len(findings)}", "", "## Stage status", "",
        "| Step | Status | Execution failure | Message |", "|---:|---|---|---|",
    ]
    for key in ["step3", "step4", "step5", "step6"]:
        stage = summary["stages"].get(key, {})
        message = str(stage.get("message", "")).replace("|", "\\|")
        lines.append(f"| {key[-1]} | {stage.get('status', 'pending')} | {'yes' if stage.get('execution_failed') else 'no'} | {message} |")
    lines.extend(["", "## Consolidated findings", ""])
    if not findings:
        lines.append("No analytical findings were consolidated.")
    else:
        lines.extend(["| ID | Step | Topic | Severity | Evidence |", "|---|---:|---|---|---|"])
        for item in findings:
            evidence = item["evidence"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{item['review_id']}` | {item['source_step']} | `{item['topic']}` | {item['severity']} | {evidence} |")
        lines.extend(["", "## Reviewer responses", ""])
        for item in findings:
            lines.extend([
                f"### [{item['review_id']}] Step {item['source_step']}: {item['topic']}", "",
                f"Evidence: {item['evidence']}", "",
                f"Recommended action: {item['recommended_action']}", "",
                "- Decision: <<< accept | revise | custom >>>",
                "- Explanation: <<<  >>>", "",
            ])
    lines.extend([
        "## Review Approval", "",
        "- Status:      <<< approve | revise | reject >>>",
        "- Reviewer:    <<<  >>>",
        "- Explanation: <<<  >>>", "",
    ])
    return "\n".join(lines)


def write_final_packet(survey_root: Path, survey: dict[str, Any], stages: dict[str, dict[str, Any]]) -> dict[str, Any]:
    output = survey_root / "Work" / "Final Review"
    output.mkdir(parents=True, exist_ok=True)
    prefix = f"{survey['countrycode']}_{survey['year']}_{survey['survey']}"
    summary_path = output / f"{prefix}_Pipeline_Summary.json"
    report_path = output / f"{prefix}_Review_Report.md"
    workbook_path = output / f"{prefix}_Review.xlsx"
    findings = consolidate_findings(stages)
    failed = any(bool(stage.get("execution_failed")) for stage in stages.values()) or any(stage.get("status") == "blocked_by_prior_failure" for stage in stages.values())
    status = "completed_with_execution_failure" if failed else "completed_with_findings" if findings else "completed"
    summary = {
        "schema_version": "gld-harmonization-pipeline-output-1.0",
        "survey": {key: survey[key] for key in ("countrycode", "year", "survey")},
        "status": status, "execution_failed": failed, "stages": stages,
        "finding_count": len(findings),
        "outputs": {"summary_json": str(summary_path.resolve()), "report_md": str(report_path.resolve()), "workbook": str(workbook_path.resolve())},
    }
    stage_rows = [{"stage": key, "status": value.get("status"), "execution_failed": value.get("execution_failed", False), "message": value.get("message", "")} for key, value in stages.items()]
    with pd.ExcelWriter(workbook_path.with_name(workbook_path.stem + ".tmp.xlsx"), engine="openpyxl") as writer:
        pd.DataFrame(stage_rows).to_excel(writer, index=False, sheet_name="stages")
        pd.DataFrame(findings).to_excel(writer, index=False, sheet_name="findings")
    workbook_path.with_name(workbook_path.stem + ".tmp.xlsx").replace(workbook_path)
    atomic_json(summary_path, summary)
    atomic_text(report_path, _markdown(summary, findings))
    return summary

