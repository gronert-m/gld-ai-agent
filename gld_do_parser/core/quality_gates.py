"""Evaluate structural quality gates for one synchronization run."""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
from typing import Any

def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists(): return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]

def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))
def evaluate_run(run_dir: Path, *, max_issues: int = 0, min_segments_per_file: int = 1) -> dict[str, Any]:
    summary = read_json(run_dir / "run_summary.json")
    documents = read_jsonl(run_dir / "document_summary.jsonl")
    events = read_jsonl(run_dir / "tag_recovery_log.jsonl")
    issues = read_jsonl(run_dir / "parsing_issues.jsonl")
    failures: list[dict[str, Any]] = []
    if summary["download_failures"]: failures.append({"check": "download_failures", "detail": summary["download_failures"]})
    if summary["issues"] > max_issues: failures.append({"check": "issue_threshold", "detail": f"{summary['issues']} > {max_issues}"})
    if len(documents) != summary["parsed_files"]: failures.append({"check": "document_summary_count", "detail": f"{len(documents)} != {summary['parsed_files']}"})
    for document in documents:
        if not document.get("source_sha256_verified"): failures.append({"check": "source_sha256_verified", "source_file": document["source_file"]})
        if not document.get("git_blob_sha_verified"): failures.append({"check": "git_blob_sha_verified", "source_file": document["source_file"]})
        if document.get("complete_segments", 0) < min_segments_per_file: failures.append({"check": "minimum_segments", "source_file": document["source_file"]})
    for event in events:
        if not str(event.get("rule_id", "")).startswith("AUTO-"): failures.append({"check": "automatic_event_id", "detail": event})
    return {"status": "passed" if not failures else "failed", "run_id": summary["run_id"], "files_checked": len(documents), "segments": summary["segments"], "issues": summary["issues"], "automatic_events": len(events), "issue_patterns": dict(Counter(item.get("issue_type", "unknown") for item in issues)), "recovery_patterns": dict(Counter(item.get("recovery_type", "unknown") for item in events)), "thresholds": {"max_issues": max_issues, "min_segments_per_file": min_segments_per_file}, "failures": failures}

