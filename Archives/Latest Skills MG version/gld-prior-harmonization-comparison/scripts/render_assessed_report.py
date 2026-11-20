#!/usr/bin/env python3
"""Render the final Step 4 report from deterministic evidence and AI notes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from validate_comparison import assessment_targets


def load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def markdown_cell(value: Any) -> str:
    return " ".join(str(value).splitlines()).replace("|", r"\|").strip()


def validate_notes(evidence: dict[str, Any], assessment: dict[str, Any]) -> dict[str, str]:
    notes = assessment.get("notes", {})
    if not isinstance(notes, dict):
        raise ValueError("assessment notes must be an object keyed by target")
    expected = assessment_targets(evidence)
    missing = sorted(target for target in expected if not str(notes.get(target, "")).strip())
    extra = sorted(set(notes) - {item["target"] for item in evidence.get("comparisons", [])})
    if missing:
        raise ValueError(f"Missing AI notes for: {', '.join(missing)}")
    if extra:
        raise ValueError(f"Unexpected AI note targets: {', '.join(extra)}")
    return {str(key): str(value).strip() for key, value in notes.items()}


def render(evidence: dict[str, Any], assessment: dict[str, Any]) -> str:
    current = evidence["current_survey"]["id"]
    lines = ["# Prior Harmonization Comparison", ""]
    if evidence["status"] == "no_prior":
        return "\n".join([
            *lines,
            f"Current survey: `{current}`.",
            "",
            "No surveys found within the six-year comparison window.",
            "",
        ])
    prior = evidence["prior_survey"]
    classification = "AI-assisted" if evidence["prior_kind"] == "ai_assisted" else "manual"
    lines.extend([
        f"Current survey: `{current}`.",
        f"Comparison survey: `{prior['survey_id']}` ({prior['version']}).",
        "It was selected as the most recent survey within the six-year comparison window.",
        f"The previous harmonization was classified as **{classification}**.",
        f"Questionnaire status: **{evidence['questionnaire_status']}**.",
        "",
    ])
    summary = str(assessment.get("summary", "")).strip()
    if summary:
        lines.extend([summary, ""])
    notes = validate_notes(evidence, assessment)
    if evidence["questionnaire_status"] == "changed":
        lines.extend(["| Variable | Note |", "| --- | --- |"])
        for item in evidence["comparisons"]:
            lines.append(
                f"| `{item['target']}` | {markdown_cell(notes[item['target']])} |"
            )
    else:
        lines.extend(["| Variable | Same | Note |", "| --- | --- | --- |"])
        for item in evidence["comparisons"]:
            same = item["code_comparison"]["same"]
            lines.append(
                f"| `{item['target']}` | {'Yes' if same else 'No'} | "
                f"{'' if same else markdown_cell(notes[item['target']])} |"
            )
    lines.extend([
        "",
        "## Sources consulted",
        "",
        f"- Previous documentation: `{evidence['inputs']['previous_documentation']}`",
        "- Country Survey Details: GLD GitHub `main`, recorded in the context manifest.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render assessed Step 4 report")
    parser.add_argument("--evidence-json", required=True, type=Path)
    parser.add_argument("--assessment-json", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--out-json", type=Path,
        help="Final JSON sidecar; defaults to updating --evidence-json in place",
    )
    args = parser.parse_args()
    try:
        evidence = load(args.evidence_json)
        assessment = load(args.assessment_json)
        result = render(evidence, assessment)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(result, encoding="utf-8")
        evidence["assessment"] = {
            "summary": str(assessment.get("summary", "")).strip(),
            "notes": validate_notes(evidence, assessment),
        }
        out_json = args.out_json or args.evidence_json
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(evidence, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {args.out}")
    print(f"Wrote {args.out_json or args.evidence_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
