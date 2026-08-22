"""Step 2.7 - Review table + dry-run audit.

Renders the human review table (Markdown + CSV) with exactly the columns named
in ``review_table.yaml`` in the contract's order, and the dry-run audit entries
with every field ``audit_log.yaml`` marks required. Nothing here moves a file;
``mode`` is always ``dry_run`` and ``verification`` is always empty.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any

from contracts import Contracts


@dataclass
class RenderResult:
    markdown: str
    csv: str
    audit_entries: list[dict[str, Any]]


# The list-valued review columns, rendered as "a; b" (empty list -> "").
_LIST_COLUMNS = {"uncertain_fields", "blocking_conditions"}

# recommended_action -> audit action code.
_ACTION_MAP = {"auto_file": "filed", "needs_human": "routed_to_human"}

# The only certainty value that needs no reason in the audit entry. Under the
# risk policy a low-risk document is filed even when the model said "review",
# so a FILED row can carry real doubt. That row is the most interesting one in
# the whole log, and dropping its reason would leave the audit trail unable to
# answer "why was this filed while the model hesitated?". Under the old binary
# rule nothing filed on anything but sure, so the question could not arise.
_CERTAINTY_NEEDING_NO_REASON = "sure"


def _column_order(contracts: Contracts) -> list[str]:
    return [c["field"] for c in contracts.raw["review_table"]["columns"]]


def _cell(row: dict[str, Any], field: str) -> str:
    value = row.get(field)
    if field in _LIST_COLUMNS:
        return "; ".join(value) if value else ""
    if value is None:
        return ""
    return str(value)


def _versions_block(contracts: Contracts) -> dict[str, Any]:
    return {
        "taxonomy_version": contracts.version_of("document_taxonomy"),
        "folder_schema_version": contracts.version_of("gffs_folder_schema"),
        "blocking_conditions_version": contracts.version_of("blocking_conditions"),
        "classification_versions_version": contracts.version_of("classification_versions"),
        "languages_version": contracts.version_of("languages"),
    }


def render(
    rows: list[dict[str, Any]],
    contracts: Contracts,
    run_id: str,
    timestamp: str,
    batch_stop: dict[str, Any] | None = None,
) -> RenderResult:
    """Render the review table and dry-run audit.

    ``rows`` is one dict per intake file carrying both display fields (the
    review columns) and audit fields (survey_id, folder_context, original_path,
    file_hash, document_type). ``batch_stop`` is an optional dict
    {codes, trigger_file, trigger_path, review_reason} describing the batch halt.
    ``run_id`` and ``timestamp`` are injected for stable golden comparison.
    """
    columns = _column_order(contracts)

    # --- Markdown ------------------------------------------------------
    md_lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join(["---"] * len(columns)) + " |"]
    for row in rows:
        md_lines.append("| " + " | ".join(_cell(row, c) for c in columns) + " |")
    markdown = "\n".join(md_lines) + "\n"

    # --- CSV -----------------------------------------------------------
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell(row, c) for c in columns])
    csv_text = buffer.getvalue()

    # --- Audit entries -------------------------------------------------
    versions = _versions_block(contracts)
    audit_entries: list[dict[str, Any]] = []
    for row in rows:
        action = _ACTION_MAP[row["recommended_action"]]
        destination = row.get("destination") or ""
        to_name = row.get("proposed_filename") or ""
        # A reason is carried when the file went to a person, and also when it
        # was FILED on a certainty other than "sure": that row was filed with
        # stated doubt and the log must say what the doubt was.
        needs_reason = (
            action == "routed_to_human"
            or row.get("certainty") != _CERTAINTY_NEEDING_NO_REASON
        )
        audit_entries.append({
            "timestamp": timestamp,
            "run_id": run_id,
            "survey_id": row.get("survey_id"),
            "folder_context": row.get("folder_context"),
            "file": row["original_filename"],
            "original_path": row.get("original_path"),
            "file_hash": row.get("file_hash"),
            "readability_status": row.get("readability_status"),
            "document_type": row.get("type"),
            "action": action,
            "mode": "dry_run",
            "from_name": row["original_filename"],
            "to_name": to_name,
            "destination": destination,
            "certainty": row.get("certainty"),
            "blocking_conditions": row.get("blocking_conditions", []),
            "decided_by": "auto",
            "verification": "",
            "review_reason": row.get("evidence_summary") if needs_reason else "",
            "error": "",
            "versions": versions,
        })

    if batch_stop:
        audit_entries.append({
            "timestamp": timestamp,
            "run_id": run_id,
            "survey_id": batch_stop.get("survey_id"),
            "folder_context": batch_stop.get("folder_context"),
            "file": batch_stop.get("trigger_file", ""),
            "original_path": batch_stop.get("trigger_path", ""),
            "file_hash": None,
            "readability_status": None,
            "document_type": None,
            "action": "blocked",
            "mode": "dry_run",
            "from_name": "",
            "to_name": "",
            "destination": "",
            "certainty": None,
            "blocking_conditions": batch_stop.get("codes", []),
            "decided_by": "auto",
            "verification": "",
            "review_reason": batch_stop.get("review_reason", "Batch halted by a block_batch condition."),
            "error": "",
            "versions": versions,
        })

    return RenderResult(markdown=markdown, csv=csv_text, audit_entries=audit_entries)
