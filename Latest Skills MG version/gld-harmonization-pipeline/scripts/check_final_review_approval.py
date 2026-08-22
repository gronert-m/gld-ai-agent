#!/usr/bin/env python3
"""Verify the human approval of the Steps 3-6 Final Review packet.

TASKS.md T7. ``report.py`` writes reviewer decision blocks and a ``## Review Approval``
block, and before this script nothing in the codebase parsed either of them: no artifact
could tell an approved packet from a rejected one, while Steps 1 and 2 both had dual-hashed
approval gates. This is the Step 3-6 gate, mirroring
``gld-harmonization/scripts/check_identification_review_approval.py``.

What it enforces
----------------
1. The approval JSON validates against ``references/final_review_approval.schema.json``
   (``gld-final-review-approval-1.0``).
2. **Dual hash.** BOTH reviewed artifacts are bound by sha256: the Review Report Markdown a
   human read, and the Pipeline Summary JSON a machine reads. Binding only the Markdown
   reproduces exactly the sidecar-changed-after-approval hole that
   ``gld_pipeline.intake._ensure_review_gate`` defends against for Steps 1 and 2.
3. The survey identity and ``finding_count`` in the approval match the summary JSON.
4. The Markdown itself agrees with the approval: every ``### [FIND-...]`` block is answered,
   no ``<<< ... >>>`` placeholder is left unfilled, the decision tokens are identical, and
   the ``## Review Approval`` status and reviewer match. The Markdown is the artifact the
   human edited; the JSON is a transcription of it, and a transcription that disagrees with
   its source is not an approval.

Decision vocabularies (one per question, no overlap)
---------------------------------------------------
* Packet approval: ``approved | revise | reject`` - identical to the Step 1 and Step 2
  gates. ``approved``, not ``approve``.
* Per-finding disposition: ``accept | revise | custom`` - pinned by
  ``gld-consolidated-findings-1.0``.

Exit codes
----------
* ``0`` GATE OPEN: a valid, hash-bound, fully answered ``approved`` packet.
* ``3`` GATE PENDING: structurally valid and hash-bound, but the status is not ``approved``.
  Matches this pipeline's existing meaning of 3 ("complete but not approved",
  ``intake._run_review_validator``) and the ``action_required`` exit in
  ``references/outcome_classes.json``.
* ``2`` GATE CLOSED: malformed, hash drift, identity mismatch, or the Markdown and the
  approval JSON disagree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import ValidationError, validate as validate_json_schema


SCHEMA_PATH = Path(__file__).resolve().parents[1] / "references" / "final_review_approval.schema.json"
STAGE = "final-review"
APPROVED = "approved"

FINDING_HEADING = re.compile(
    r"^###\s*\[(FIND-[0-9a-f]{12})\]\s*Step\s*([3-6])\s*:\s*(.*?)\s*$", re.MULTILINE
)
ANY_HEADING = re.compile(r"^#{2,6}\s", re.MULTILINE)
APPROVAL_HEADING = re.compile(r"^##\s*Review Approval\s*$", re.MULTILINE)
PLACEHOLDER = re.compile(r"<<<.*?>>>", re.DOTALL)


class GateClosed(ValueError):
    """The packet is not a valid approval."""


class GatePending(ValueError):
    """The packet is valid but the reviewer has not approved it."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _section(text: str, start: int) -> str:
    following = ANY_HEADING.search(text, start)
    return text[start:following.start()] if following else text[start:]


def _field(block: str, name: str) -> str | None:
    match = re.search(rf"^-\s*{re.escape(name)}:\s*(.*?)\s*$", block, re.MULTILINE)
    return match.group(1).strip() if match else None


def _filled(value: str | None) -> str | None:
    """Return the reviewer's answer, or None when the placeholder was never replaced."""
    if value is None:
        return None
    if PLACEHOLDER.search(value):
        return None
    collapsed = " ".join(value.split())
    return collapsed or None


def parse_report(text: str) -> dict[str, Any]:
    """Extract the reviewer's own answers from the Markdown they edited."""
    blocks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in FINDING_HEADING.finditer(text):
        finding_id = match.group(1)
        if finding_id in seen:
            raise GateClosed(f"report contains duplicate decision blocks for {finding_id}")
        seen.add(finding_id)
        body = _section(text, match.end())
        blocks.append({
            "finding_id": finding_id,
            "source_step": int(match.group(2)),
            "topic": match.group(3),
            "decision": _filled(_field(body, "Decision")),
            "explanation": _filled(_field(body, "Explanation")),
        })
    approval_match = APPROVAL_HEADING.search(text)
    if approval_match is None:
        raise GateClosed("report has no '## Review Approval' block")
    approval_body = _section(text, approval_match.end())
    return {
        "items": blocks,
        "status": _filled(_field(approval_body, "Status")),
        "reviewer": _filled(_field(approval_body, "Reviewer")),
        "explanation": _filled(_field(approval_body, "Explanation")),
    }


def _check_identity(approval: dict[str, Any], summary: dict[str, Any]) -> None:
    if approval.get("stage") != STAGE:
        raise GateClosed(f"approval stage is not {STAGE}: {approval.get('stage')!r}")
    approved_survey = approval.get("survey", {})
    packet_survey = summary.get("survey", {})
    normalized = {
        "countrycode": str(approved_survey.get("countrycode", "")),
        "year": str(approved_survey.get("year", "")),
        "survey": str(approved_survey.get("survey", "")),
    }
    target = {
        "countrycode": str(packet_survey.get("countrycode", "")),
        "year": str(packet_survey.get("year", "")),
        "survey": str(packet_survey.get("survey", "")),
    }
    if normalized != target:
        raise GateClosed(f"approval survey {normalized} does not match the packet survey {target}")


def _check_hashes(approval: dict[str, Any], report: Path, summary_json: Path) -> None:
    if approval.get("source_report") != report.name:
        raise GateClosed("approval source_report does not match the supplied report")
    if approval.get("source_report_sha256") != _sha256(report):
        raise GateClosed("review report changed after approval was created")
    if approval.get("source_sidecar") != summary_json.name:
        raise GateClosed("approval source_sidecar does not match the supplied summary JSON")
    if approval.get("source_sidecar_sha256") != _sha256(summary_json):
        raise GateClosed("pipeline summary JSON changed after approval was created")


def _check_coverage(approval: dict[str, Any], summary: dict[str, Any]) -> None:
    items = approval.get("items", [])
    declared = approval.get("finding_count")
    packet_count = summary.get("finding_count")
    if declared != packet_count:
        raise GateClosed(
            f"approval finding_count {declared} does not match the packet finding_count {packet_count}"
        )
    if len(items) != declared:
        raise GateClosed(f"approval carries {len(items)} decisions for {declared} findings")
    identifiers = [str(item.get("finding_id")) for item in items]
    duplicates = sorted({value for value in identifiers if identifiers.count(value) > 1})
    if duplicates:
        raise GateClosed(f"approval repeats finding_id(s): {', '.join(duplicates)}")


def _check_report_agreement(approval: dict[str, Any], parsed: dict[str, Any]) -> None:
    approval_items = {str(item.get("finding_id")): item for item in approval.get("items", [])}
    report_items = {item["finding_id"]: item for item in parsed["items"]}
    only_report = sorted(set(report_items) - set(approval_items))
    only_approval = sorted(set(approval_items) - set(report_items))
    if only_report:
        raise GateClosed(f"report findings absent from the approval: {', '.join(only_report)}")
    if only_approval:
        raise GateClosed(f"approval decisions absent from the report: {', '.join(only_approval)}")

    unanswered = sorted(key for key, item in report_items.items() if item["decision"] is None)
    if unanswered:
        raise GateClosed(
            "report still carries unfilled <<< >>> decision placeholders for: " + ", ".join(unanswered)
        )
    unexplained = sorted(key for key, item in report_items.items() if item["explanation"] is None)
    if unexplained:
        raise GateClosed(
            "report still carries unfilled <<< >>> explanation placeholders for: " + ", ".join(unexplained)
        )
    disagreements = sorted(
        f"{key} (report {report_items[key]['decision']!r} vs approval {approval_items[key].get('decision')!r})"
        for key in report_items
        if report_items[key]["decision"] != approval_items[key].get("decision")
    )
    if disagreements:
        raise GateClosed("approval decisions disagree with the report: " + "; ".join(disagreements))
    mis_stepped = sorted(
        key for key in report_items
        if report_items[key]["source_step"] != approval_items[key].get("source_step")
    )
    if mis_stepped:
        raise GateClosed("approval source_step disagrees with the report for: " + ", ".join(mis_stepped))

    if parsed["status"] is None:
        raise GateClosed("report '## Review Approval' status placeholder was never filled in")
    if parsed["status"] != approval.get("status"):
        raise GateClosed(
            f"report approval status {parsed['status']!r} does not match the approval JSON "
            f"status {approval.get('status')!r}"
        )
    if parsed["reviewer"] is None:
        raise GateClosed("report '## Review Approval' reviewer placeholder was never filled in")
    if parsed["reviewer"] != " ".join(str(approval.get("reviewer", "")).split()):
        raise GateClosed("report reviewer does not match the approval JSON reviewer")
    if parsed["explanation"] is None:
        raise GateClosed("report '## Review Approval' explanation placeholder was never filled in")


def check(approval_json: Path, report: Path, summary_json: Path) -> None:
    approval = json.loads(approval_json.read_text(encoding="utf-8-sig"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))
    validate_json_schema(instance=approval, schema=schema)
    summary = json.loads(summary_json.read_text(encoding="utf-8-sig"))

    _check_identity(approval, summary)
    _check_hashes(approval, report, summary_json)
    _check_coverage(approval, summary)

    status = approval.get("status")
    if status != APPROVED:
        raise GatePending(f"final review status is {status!r}, not {APPROVED!r}")

    _check_report_agreement(approval, parse_report(report.read_text(encoding="utf-8-sig")))


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the Steps 3-6 final-review approval")
    parser.add_argument("--approval-json", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path, help="the *_Review_Report.md a human edited")
    parser.add_argument("--summary-json", required=True, type=Path, help="the *_Pipeline_Summary.json sidecar")
    args = parser.parse_args()
    try:
        check(args.approval_json, args.report, args.summary_json)
    except GatePending as exc:
        print(f"GATE PENDING: {exc}", file=sys.stderr)
        return 3
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        print(f"GATE CLOSED: {exc}", file=sys.stderr)
        return 2
    print("GATE OPEN: valid final-review approval")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
