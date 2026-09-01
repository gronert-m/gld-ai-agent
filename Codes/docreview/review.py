"""Create the review-stage artifacts for one document-review batch.

``render`` returns a ``RenderResult`` with the human review table in Markdown
and CSV plus dry-run audit entries (records of proposed actions that move no
files). This is the review stage in the nine-stage ``docreview`` pipeline:
intake, readability, handover, classify, assemble, blocking, decide, review,
filing. The input rows already contain the decisions from earlier stages.

The table columns come from ``review_table.yaml``. The audit entries use the
field order and action codes expected by ``audit_log.yaml`` and include the
contract versions needed to interpret the run later. This module formats and
records proposed actions; it does not write files or move survey documents.
``run_read_path`` writes the artifacts, and ``run_full`` may later file
documents and patch the audit entries with live filing outcomes.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any

from contracts import Contracts


@dataclass
class RenderResult:
    """The formatted table and audit records returned by the review stage."""

    markdown: str
    csv: str
    audit_entries: list[dict[str, Any]]


# Flatten list-valued cells so the same values fit cleanly in Markdown and CSV.
_LIST_COLUMNS = {"uncertain_fields", "blocking_conditions"}

# Translate review recommendations into the action codes used by the audit log.
_ACTION_MAP = {"auto_file": "filed", "needs_human": "routed_to_human"}

# A file may be recommended for filing with ``review`` certainty when its type
# is low risk. Only ``sure`` means the audit needs no explanation of doubt.
_CERTAINTY_NEEDING_NO_REASON = "sure"


def _column_order(contracts: Contracts) -> list[str]:
    """Return the review-table fields in contract order."""

    return [c["field"] for c in contracts.raw["review_table"]["columns"]]


def _cell(row: dict[str, Any], field: str) -> str:
    """Convert one row value to the text shared by Markdown and CSV."""

    value = row.get(field)
    if field in _LIST_COLUMNS:
        return "; ".join(value) if value else ""
    if value is None:
        return ""
    return str(value)


def _versions_block(contracts: Contracts) -> dict[str, Any]:
    """Return the contract versions that make an audit entry reproducible."""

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
    """Return review-table formats and provisional audit entries.

    ``rows`` contains one record per intake file, with both review-table values
    and the identifying details needed by the audit. ``batch_stop`` describes an
    optional whole-batch halt and its trigger. The caller supplies ``run_id`` and
    ``timestamp`` so every output from the same run carries the same identity.

    The audit entries are provisional: they use ``mode='dry_run'`` and leave
    verification empty because this function performs no filing. ``run_full``
    copies and patches those entries when it runs the filing stage.
    """
    # Freeze the contract order for this render call so the Markdown and CSV
    # views cannot diverge while formatting the same batch.
    columns = _column_order(contracts)

    # Create the reviewer-facing table first. Every cell passes through the
    # shared formatter so empty values and list-valued fields read the same way
    # in both human-facing Markdown and machine-friendly CSV.
    md_lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join(["---"] * len(columns)) + " |"]
    for row in rows:
        md_lines.append("| " + " | ".join(_cell(row, c) for c in columns) + " |")
    markdown = "\n".join(md_lines) + "\n"

    # Create the CSV companion with the same columns and cell text. ``csv.writer``
    # preserves delimiters and quotes inside evidence summaries.
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell(row, c) for c in columns])
    csv_text = buffer.getvalue()

    # Create one proposed-action audit entry per review row. The shared versions
    # block ties each recommendation to the frozen contracts used by this run.
    versions = _versions_block(contracts)
    audit_entries: list[dict[str, Any]] = []
    for row in rows:
        action = _ACTION_MAP[row["recommended_action"]]
        destination = row.get("destination") or ""
        to_name = row.get("proposed_filename") or ""
        # Preserve the reason whenever a person must review the row or when a
        # low-risk file is proposed for filing with ``review`` certainty. Only a
        # ``sure`` filing has no stated doubt to explain.
        needs_reason = (
            action == "routed_to_human"
            or row.get("certainty") != _CERTAINTY_NEEDING_NO_REASON
        )
        # Emit the audit contract's shape with empty optional values included.
        # Stable keys make dry-run and live audit entries easy to compare.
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

    # Record a whole-batch halt as its own event. The separate ``blocked`` entry
    # names the run-level conditions and their trigger so the halt is visible
    # even when individual rows also carry blocking conditions.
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

    # Return only in-memory artifacts. The orchestrator decides where to write
    # them and whether the filing stage must patch the audit outcomes.
    return RenderResult(markdown=markdown, csv=csv_text, audit_entries=audit_entries)
