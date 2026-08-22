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
    content_block: bool = False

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
            content_block=bool(rule.get("content_block", False)),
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


#: A registered check only blocks Step 6 when its rule opts in AND it landed in one of
#: these ledger statuses. ``not_applicable`` / ``not_accessible`` / ``passed`` never block.
CONTENT_BLOCKING_STATUSES = frozenset({"flagged", "failed"})


def content_blocking_checks(
    records: list[CheckRecord],
    opted_in: set[str] | None = None,
) -> list[str]:
    """Return the sorted check_ids whose finding must stop the run.

    Membership is an EXPLICIT OPT-IN, carried by ``"content_block": true`` on the rule in
    ``validation_rules.json`` (or, for a synthetic ledger, by ``opted_in``). It is never
    "any severity=error": every existing error-severity finding in this skill is advisory
    and blanket-blocking them would false-fail runs that are correct today.
    """
    blocking: set[str] = set()
    for record in records:
        if record.status not in CONTENT_BLOCKING_STATUSES:
            continue
        if record.content_block or (opted_in is not None and record.check_id in opted_in):
            blocking.add(record.check_id)
    return sorted(blocking)


def summarize_run(
    records: list[CheckRecord],
    issues: list[Issue],
    opted_in: set[str] | None = None,
) -> dict[str, Any]:
    """Summarize the ledger, separating a CONTENT block from an EXECUTION failure.

    ``execution_failed`` keeps its original meaning exactly: a check, the input contract,
    or an output write crashed. ``content_block`` is a distinct channel for "the data is
    wrong", and it clears ``advance_to_step_6`` WITHOUT claiming an execution fault --
    mislabelling a semantic fault as an execution fault is the failure this channel
    exists to prevent. Neither the run ``status`` enum nor the process exit code gains a
    new value, because the pipeline runner accepts only the existing ones.
    """
    status_counts: dict[str, int] = {}
    for record in records:
        status_counts[record.status] = status_counts.get(record.status, 0) + 1
    base = summarize(issues)
    base["check_count"] = len(records)
    base["status_counts"] = status_counts
    base["execution_failed"] = status_counts.get("failed", 0) > 0
    blocking = content_blocking_checks(records, opted_in)
    base["content_block"] = bool(blocking)
    base["content_blocking_checks"] = blocking
    base["advance_to_step_6"] = not base["execution_failed"] and not base["content_block"]
    base["status"] = (
        "completed_with_execution_failure"
        if base["execution_failed"]
        else "completed_with_findings"
        if status_counts.get("flagged", 0) > 0
        else "completed"
    )
    return base
