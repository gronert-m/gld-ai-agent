"""Validate the persisted corpus against the current GitHub catalog."""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
from typing import Any

def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not path.exists(): return [], [{"check": "file_exists", "detail": str(path)}]
    rows, failures = [], []
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip(): continue
        try: rows.append(json.loads(line))
        except json.JSONDecodeError as error: failures.append({"check": "json_valid", "line": line_number, "detail": str(error)})
    return rows, failures

def validate_records(rows: list[dict[str, Any]], catalog: list[dict[str, Any]], failures: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    failures = list(failures or [])
    catalog_by_path = {row.get("path"): row for row in catalog}
    required = {"document_id", "segment_id", "source_file", "source_path", "commit", "git_blob_sha", "sha256", "source_permalink", "segment_type", "name", "start_line", "end_line", "raw_text", "parse_status"}
    seen = set()
    for row in rows:
        identifier = row.get("segment_id", "<missing>")
        missing = sorted(required - set(row))
        if missing: failures.append({"segment_id": identifier, "check": "required_fields", "detail": ", ".join(missing)}); continue
        if identifier in seen: failures.append({"segment_id": identifier, "check": "unique_segment_id", "detail": "Duplicate segment_id."})
        seen.add(identifier)
        if row["start_line"] < 1 or row["end_line"] < row["start_line"]: failures.append({"segment_id": identifier, "check": "line_range", "detail": "Invalid line range."})
        if not row["raw_text"]: failures.append({"segment_id": identifier, "check": "raw_text_present", "detail": "Empty block."})
        source = catalog_by_path.get(row["source_path"])
        if source is None: failures.append({"segment_id": identifier, "check": "source_in_current_catalog", "detail": row["source_path"]})
        elif source["git_blob_sha"] != row["git_blob_sha"]: failures.append({"segment_id": identifier, "check": "blob_sha_matches_catalog", "detail": row["source_path"]})
    summary = {"status": "passed" if not failures else "failed", "records_checked": len(rows), "catalog_files": len(catalog), "unique_segment_ids": len(seen) == len(rows), "failures": len(failures), "failure_counts": dict(Counter(item["check"] for item in failures))}
    return summary, failures

def validate_corpus(corpus_path: Path, catalog_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows, failures = read_jsonl(corpus_path)
    catalog, catalog_failures = read_jsonl(catalog_path)
    return validate_records(rows, catalog, failures + catalog_failures)