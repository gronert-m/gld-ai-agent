from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Issue:
    block: str
    check_id: str
    variable: str
    severity: str
    message: str
    observed: Any = None
    expected: Any = None
    denominator: Any = None
    source: str = "python"
    context_notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CheckRecord:
    check_id: str
    family: str
    description: str
    status: str
    disposition: str = "python"
    variables: list[str] = field(default_factory=list)
    finding_count: int = 0
    severity: str = ""
    message: str = ""
    source: str = "python"
    context_notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def issue(
    block: str,
    check_id: str,
    variable: str,
    severity: str,
    message: str,
    observed: Any = None,
    expected: Any = None,
    denominator: Any = None,
    source: str = "python",
) -> Issue:
    return Issue(
        block=block,
        check_id=check_id,
        variable=variable,
        severity=severity,
        message=message,
        observed=observed,
        expected=expected,
        denominator=denominator,
        source=source,
    )


def summarize(issues: list[Issue]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for item in issues:
        counts[item.severity] = counts.get(item.severity, 0) + 1
    return {
        "issue_count": len(issues),
        "severity_counts": counts,
    }


def build_check_ledger(
    rules: list[dict[str, Any]],
    issues: list[Issue],
    columns: set[str],
    family_failures: dict[str, str] | None = None,
    inaccessible_checks: set[str] | None = None,
    status_overrides: dict[str, str] | None = None,
) -> list[CheckRecord]:
    """Build one deterministic status row for every registered validation check."""
    family_failures = family_failures or {}
    inaccessible_checks = inaccessible_checks or set()
    status_overrides = status_overrides or {}
    findings: dict[str, list[Issue]] = {}
    for item in issues:
        findings.setdefault(item.check_id, []).append(item)

    records: list[CheckRecord] = []
    registered: set[str] = set()
    for rule in rules:
        check_id = str(rule["check_id"])
        finding_ids = {check_id, *rule.get("finding_ids", [])}
        registered.update(finding_ids)
        family = str(rule["family"])
        required_all = set(rule.get("requires_all", []))
        required_any = set(rule.get("requires_any", []))
        applicable = required_all.issubset(columns) and (
            not required_any or bool(required_any & columns)
        )
        finding_prefixes = tuple(rule.get("finding_prefixes", []))
        finding_blocks = set(rule.get("finding_blocks", []))
        matched = [
            item
            for item in issues
            if item.check_id in finding_ids
            or (finding_prefixes and item.check_id.startswith(finding_prefixes))
            or item.block in finding_blocks
        ]
        if check_id in family_failures:
            status = "failed"
            message = family_failures[check_id]
        elif family in family_failures:
            status = "failed"
            message = family_failures[family]
        elif matched:
            status = "flagged"
            message = matched[0].message
        elif check_id in status_overrides:
            status = status_overrides[check_id]
            message = {
                "passed": "External comparison completed without a finding.",
                "not_applicable": "Required harmonized inputs are not available for this comparison.",
                "not_accessible": "Required external benchmark data could not be accessed.",
            }.get(status, "External comparison status recorded.")
        elif check_id in inaccessible_checks:
            status = "not_accessible"
            message = "Required external benchmark data could not be accessed."
        elif not applicable:
            status = "not_applicable"
            message = "Required harmonized variables are not present for this check."
        else:
            status = "passed"
            message = "No finding was produced."
        records.append(CheckRecord(
            check_id=check_id,
            family=family,
            description=str(rule["description"]),
            status=status,
            disposition=str(rule.get("disposition", "python")),
            variables=list(rule.get("requires_all", [])) + list(rule.get("requires_any", [])),
            finding_count=len(matched),
            severity=matched[0].severity if matched else "",
            message=message,
            source=str(rule.get("source", "python")),
            context_notes=str(rule.get("notes", "")),
        ))

    for check_id in sorted(set(findings) - registered):
        matched = findings[check_id]
        records.append(CheckRecord(
            check_id=check_id,
            family=matched[0].block,
            description=matched[0].message,
            status="flagged",
            disposition="unregistered_finding",
            variables=[matched[0].variable] if matched[0].variable else [],
            finding_count=len(matched),
            severity=matched[0].severity,
            message=matched[0].message,
            source=matched[0].source,
        ))
    return records


def summarize_run(records: list[CheckRecord], issues: list[Issue]) -> dict[str, Any]:
    status_counts: dict[str, int] = {}
    for record in records:
        status_counts[record.status] = status_counts.get(record.status, 0) + 1
    base = summarize(issues)
    base["check_count"] = len(records)
    base["status_counts"] = status_counts
    base["execution_failed"] = status_counts.get("failed", 0) > 0
    base["advance_to_step_6"] = not base["execution_failed"]
    base["status"] = (
        "completed_with_execution_failure"
        if base["execution_failed"]
        else "completed_with_findings"
        if status_counts.get("flagged", 0) > 0
        else "completed"
    )
    return base
