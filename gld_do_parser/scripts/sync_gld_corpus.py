"""Synchronize a current GLD block corpus directly from GitHub."""
from __future__ import annotations
import argparse
import hashlib
import json
import random
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from core.parser_core import DEFAULT_OUTPUT, FILENAME, parse_content
from core.quality_gates import evaluate_run
from core.validation_core import validate_records
from core.run_log import write_run_log

OWNER, REPOSITORY, BRANCH = "worldbank", "gld", "main"
DATA = PROJECT_ROOT / "data"
CATALOG_CURRENT = DATA / "catalogs" / "gld_do_catalog_current.jsonl"
PROCESSED_STATE = DATA / "state" / "processed_files.jsonl"
SAMPLE_STATE = DATA / "state" / "processed_sample_files.jsonl"
CORPUS = DEFAULT_OUTPUT


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists(): return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]

def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")

def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
def get_json(url: str) -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "gld-do-parser"})
    with urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))

def get_bytes(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "gld-do-parser"})
    with urlopen(request, timeout=60) as response:
        return response.read()

def github_catalog() -> tuple[str, list[dict[str, Any]]]:
    commit = get_json(f"https://api.github.com/repos/{OWNER}/{REPOSITORY}/commits/{BRANCH}")["sha"]
    tree = get_json(f"https://api.github.com/repos/{OWNER}/{REPOSITORY}/git/trees/{commit}?recursive=1")
    if tree.get("truncated"):
        raise RuntimeError("GitHub tree response was truncated; do not continue with an incomplete catalog.")
    rows = []
    for item in tree["tree"]:
        path = item["path"]
        if item["type"] == "blob" and path.startswith("GLD/") and path.endswith(".do"):
            filename = Path(path).name
            match = FILENAME.match(filename)
            row = {"path": path, "filename": filename, "repository": f"{OWNER}/{REPOSITORY}", "repository_commit": commit, "git_blob_sha": item["sha"], "file_size": item.get("size"), "source_permalink": f"https://github.com/{OWNER}/{REPOSITORY}/blob/{commit}/{quote(path)}", "raw_url": f"https://raw.githubusercontent.com/{OWNER}/{REPOSITORY}/{commit}/{quote(path)}", "parse_eligible": bool(match)}
            if match:
                fields = match.groupdict()
                suffix = fields["name_suffix"].upper()
                row["document_id"] = f"{fields['country']}_{fields['year']}_{fields['survey']}_{fields['study_version']}_M_{fields['harmonization_version']}_A_GLD"
                row["filename_status"] = "standard" if suffix == "_A_GLD_ALL" else "accepted_variant"
                row["filename_variant"] = None if suffix == "_A_GLD_ALL" else {"_A_GLD": "missing_all_suffix", "_ALL_GLD": "all_before_gld_missing_a_marker"}[suffix]
            rows.append(row)
    rows = resolve_duplicate_sources(rows)
    return commit, sorted(rows, key=lambda row: row["path"] )

def resolve_duplicate_sources(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For repeated eligible filenames, keep only the source in its matching survey/version folders."""
    by_document: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["parse_eligible"]:
            by_document.setdefault(row["document_id"].casefold(), []).append(row)
    for group in by_document.values():
        if len(group) < 2:
            continue
        stem = group[0]["document_id"].casefold()
        match = FILENAME.match(group[0]["filename"])
        if not match:
            continue
        metadata = match.groupdict()
        survey_folder = f"{metadata['country']}_{metadata['year']}_{metadata['survey']}".casefold()
        version_matches = [row for row in group if any(part.casefold() == stem for part in Path(row["path"]).parts[:-1])]
        survey_matches = [row for row in version_matches if survey_folder in {part.casefold() for part in Path(row["path"]).parts[:-1]}]
        standard_matches = [row for row in survey_matches if row.get("filename_status") == "standard"]
        winner = standard_matches[0] if len(standard_matches) == 1 else (survey_matches[0] if len(survey_matches) == 1 else (version_matches[0] if len(version_matches) == 1 else None))
        if winner is None:
            for row in group:
                row["parse_eligibility_warning"] = "Duplicate eligible filename has no unique matching survey/version path; all copies remain eligible for validation to flag ambiguity."
            continue
        for row in group:
            if row is not winner:
                row["parse_eligible"] = False
                row["parse_exclusion_reason"] = "duplicate_document_noncanonical_source"
                row["canonical_source_path"] = winner["path"]
    return rows
def classify(current: list[dict[str, Any]], previous: list[dict[str, Any]]) -> list[dict[str, Any]]:
    old, old_blobs = {row["path"]: row for row in previous}, {}
    for row in previous: old_blobs.setdefault(row["git_blob_sha"], []).append(row)
    current_paths = {row["path"] for row in current}
    changes = []
    for row in current:
        before = old.get(row["path"])
        kind = "new" if before is None else ("modified" if before["git_blob_sha"] != row["git_blob_sha"] else ("eligibility_changed" if before.get("parse_eligible") != row.get("parse_eligible") or before.get("filename_variant") != row.get("filename_variant") else "unchanged"))
        if kind == "new" and row["git_blob_sha"] in old_blobs:
            kind = "renamed"
        changes.append({"change_type": kind, "path": row["path"], "previous_path": (old_blobs[row["git_blob_sha"]][0]["path"] if kind == "renamed" else None), "previous_blob_sha": before.get("git_blob_sha") if before else None, "current_blob_sha": row["git_blob_sha"]})
    for row in previous:
        if row["path"] not in current_paths:
            changes.append({"change_type": "deleted", "path": row["path"], "previous_path": row["path"], "previous_blob_sha": row["git_blob_sha"], "current_blob_sha": None})
    return changes

def classify_sample_update(catalog: list[dict[str, Any]], previous: list[dict[str, Any]], selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compare tracked sample files with GitHub and add a new selected subset."""
    current_by_path = {row["path"]: row for row in catalog}
    old_by_path = {row["path"]: row for row in previous}
    old_blobs: dict[str, list[dict[str, Any]]] = {}
    for row in previous: old_blobs.setdefault(row["git_blob_sha"], []).append(row)
    changes = []
    for path, before in old_by_path.items():
        current = current_by_path.get(path)
        if current:
            kind = "unchanged" if current["git_blob_sha"] == before["git_blob_sha"] else "modified"
            changes.append({"change_type": kind, "path": path, "previous_path": None, "previous_blob_sha": before["git_blob_sha"], "current_blob_sha": current["git_blob_sha"]})
            continue
        renamed_to = next((row for row in catalog if row["git_blob_sha"] == before["git_blob_sha"]), None)
        if renamed_to:
            changes.append({"change_type": "renamed", "path": renamed_to["path"], "previous_path": path, "previous_blob_sha": before["git_blob_sha"], "current_blob_sha": renamed_to["git_blob_sha"]})
        else:
            changes.append({"change_type": "deleted", "path": path, "previous_path": path, "previous_blob_sha": before["git_blob_sha"], "current_blob_sha": None})
    for row in selected:
        if row["path"] not in old_by_path:
            changes.append({"change_type": "new", "path": row["path"], "previous_path": None, "previous_blob_sha": None, "current_blob_sha": row["git_blob_sha"]})
    return changes
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("sample", "full", "audit"), required=True)
    parser.add_argument("--sample-size", type=int, default=10)
    parser.add_argument("--seed", type=int, default=20260923)
    parser.add_argument("--max-issues", type=int, default=0, help="Maximum parsing issues allowed by the integrated quality gate.")
    args = parser.parse_args()
    now = datetime.now(ZoneInfo("America/New_York"))
    run_id = f"sync_{now.strftime('%Y%m%dT%H%M%S%f_%Z')}"
    run_dir = DATA / "runs" / run_id
    commit, catalog = github_catalog()
    catalog_by_path = {row["path"]: row for row in catalog}
    eligible_catalog = [row for row in catalog if row["parse_eligible"]]
    output = None
    state_path = None
    if args.mode == "sample":
        previous = read_jsonl(SAMPLE_STATE)
        tracked_paths = {row["path"] for row in previous}
        candidates = [row for row in eligible_catalog if row["path"] not in tracked_paths]
        selected = random.Random(args.seed).sample(candidates, min(args.sample_size, len(candidates)))
        changes = classify_sample_update(catalog, previous, selected)
        targets = [catalog_by_path[event["path"]] for event in changes if event["change_type"] in {"new", "modified", "renamed", "eligibility_changed"}]
        output = DATA / "corpus" / "gld_blocks_sample.jsonl"
        state_path = SAMPLE_STATE
    elif args.mode == "full":
        previous = read_jsonl(PROCESSED_STATE)
        changes = classify(catalog, previous)
        targets = [catalog_by_path[event["path"]] for event in changes if event["change_type"] in {"new", "modified", "renamed", "eligibility_changed"} and catalog_by_path[event["path"]]["parse_eligible"]]
        output = CORPUS
        state_path = PROCESSED_STATE
        selected = targets
    else:
        changes = []
        selected = eligible_catalog
        targets = eligible_catalog
    records, issues, events, summaries, failures = [], [], [], [], []
    for source in targets:
        try:
            content = get_bytes(source["raw_url"])
            provenance = {**source, "sha256": hashlib.sha256(content).hexdigest()}
            file_records, file_issues, document_summary, file_events = parse_content(source["filename"], content, provenance)
            if not document_summary["source_sha256_verified"] or not document_summary["git_blob_sha_verified"]:
                raise RuntimeError("Downloaded bytes do not match recorded source identifiers.")
            records.extend(file_records); issues.extend(file_issues); events.extend(file_events); summaries.append(document_summary)
        except Exception as error:
            failures.append({"path": source["path"], "error": str(error)})
    candidate_records: list[dict[str, Any]] = []
    next_state: list[dict[str, Any]] = []
    if output:
        replaced = {source["path"] for source in targets}
        removed = {event["path"] for event in changes if event["change_type"] == "deleted"}
        removed.update(event["path"] for event in changes if event["change_type"] == "eligibility_changed" and not catalog_by_path[event["path"]]["parse_eligible"])
        removed.update(event["previous_path"] for event in changes if event["change_type"] == "renamed" and event["previous_path"])
        existing = [row for row in read_jsonl(output) if row.get("source_path") not in replaced | removed]
        candidate_records = existing + records
        if args.mode == "sample":
            next_paths = {event["path"] for event in changes if event["change_type"] != "deleted"}
            next_state = [catalog_by_path[path] for path in sorted(next_paths)]
        else:
            next_state = catalog
    change_rows = [{"run_id": run_id, "repository_commit": commit, **event} for event in changes]
    write_jsonl(run_dir / "catalog.jsonl", catalog)
    write_jsonl(run_dir / "changes.jsonl", change_rows)
    write_jsonl(run_dir / "sample.jsonl", selected)
    write_jsonl(run_dir / "document_summary.jsonl", summaries)
    write_jsonl(run_dir / "parsing_issues.jsonl", issues)
    write_jsonl(run_dir / "tag_recovery_log.jsonl", events)
    write_jsonl(run_dir / "failures.jsonl", failures)
    exceptional_changes = sum(event["change_type"] in {"modified", "deleted", "renamed"} for event in changes)
    summary = {"run_id": run_id, "mode": args.mode, "repository_commit": commit, "catalog_files": len(catalog), "eligible_files": len(eligible_catalog), "selected_files": len(targets), "parsed_files": len(summaries), "segments": len(records), "issues": len(issues), "automatic_events": len(events), "download_failures": len(failures), "exceptional_changes": exceptional_changes, "random_seed": args.seed if args.mode == "sample" else None, "sample_size": args.sample_size if args.mode == "sample" else None}
    write_json(run_dir / "run_summary.json", summary)
    quality_gate = evaluate_run(run_dir, max_issues=args.max_issues)
    if output:
        corpus_validation, validation_failures = validate_records(candidate_records, catalog)
        write_json(run_dir / "corpus_validation.json", corpus_validation)
        write_jsonl(run_dir / "corpus_validation_failures.jsonl", validation_failures)
    else:
        corpus_validation = {"status": "not_applicable", "records_checked": 0, "failures": 0}
        write_json(run_dir / "corpus_validation.json", corpus_validation)
        write_jsonl(run_dir / "corpus_validation_failures.jsonl", [])
    write_json(run_dir / "quality_gate.json", quality_gate)
    status = "completed" if not failures and quality_gate["status"] == "passed" and corpus_validation["status"] in {"passed", "not_applicable"} else "failed"
    summary.update({"quality_gate_status": quality_gate["status"], "corpus_validation_status": corpus_validation["status"], "status": status})
    write_json(run_dir / "run_summary.json", summary)
    if status == "completed" and output:
        write_jsonl(output, candidate_records)
        write_jsonl(state_path, next_state)
        if args.mode == "full": write_jsonl(CATALOG_CURRENT, catalog)
    log_path = write_run_log(PROJECT_ROOT, "sync", status, inputs={"mode": args.mode, "commit": commit, "max_issues": args.max_issues}, outputs=([str(output.relative_to(PROJECT_ROOT))] if output and status == "completed" else []) + [str(run_dir.relative_to(PROJECT_ROOT))], metrics=summary, run_id=run_id)
    print(f"Sync {status}: {len(summaries)} file(s), {len(records)} block(s), {len(failures)} download failure(s), quality gate {quality_gate['status']}, corpus validation {corpus_validation['status']}. Log: {log_path}")
    return 0 if status == "completed" else 1
if __name__ == "__main__": raise SystemExit(main())






