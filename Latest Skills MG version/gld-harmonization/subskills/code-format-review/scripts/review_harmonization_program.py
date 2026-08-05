#!/usr/bin/env python3
"""Hard-stop structural review and atomic promotion of a Step 3 program."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from template_program import (
    DEFAULT_TEMPLATE_URL,
    ContractError,
    assemble_template,
    executable_fingerprint,
    fetch_template,
    format_presentation,
    immutable_projection,
    load_json,
    normalize_line_endings,
    read_text,
    section_headings,
    section_text,
    sha256_json,
    sha256_text,
    validate_tag_structure,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--assembly-manifest", type=Path, required=True)
    parser.add_argument("--production-program", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--survey-prefix", required=True)
    parser.add_argument("--template-url", default=DEFAULT_TEMPLATE_URL)
    parser.add_argument("--template-file", type=Path)
    return parser.parse_args()


def record(
    checks: list[dict[str, Any]],
    violations: list[str],
    name: str,
    passed: bool,
    failure: str,
) -> None:
    checks.append({"name": name, "passed": passed})
    if not passed:
        violations.append(failure)


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def render_memo(review: dict[str, Any]) -> str:
    changes = review.get("presentation_changes", {})
    lines = [
        "# GLD Harmonization Format Review",
        "",
        f"- Status: **{review['status'].upper()}**",
        f"- Candidate: {review['candidate']['path']}",
        f"- Production program: {review['promotion']['production_program']}",
        f"- Live template SHA-256: {review.get('template', {}).get('sha256', 'unavailable')}",
        "",
        "## Checks",
        "",
    ]
    lines.extend(
        f"- [{'x' if check['passed'] else ' '}] {check['name']}"
        for check in review["checks"]
    )
    lines.extend([
        "",
        "## Presentation changes",
        "",
        f"- Assignment-spacing lines: {changes.get('assignment_spacing_lines', 0)}",
        f"- Editable targets: {', '.join(changes.get('editable_targets', [])) or 'none'}",
        f"- Line endings normalized: {changes.get('line_endings_normalized', False)}",
        "",
        "## Violations",
        "",
    ])
    lines.extend(
        [f"- {violation}" for violation in review["violations"]]
        or ["- None."]
    )
    lines.extend([
        "",
        "## Promotion",
        "",
        "- Reviewed program promoted atomically."
        if review["promotion"]["promoted"]
        else "- No production program was changed.",
    ])
    if review["promotion"].get("backup"):
        lines.append(f"- Previous production backup: {review['promotion']['backup']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    args = parse_args()
    checks: list[dict[str, Any]] = []
    violations: list[str] = []
    template_meta: dict[str, Any] = {}
    changes: dict[str, Any] = {}
    backup: str | None = None
    promoted = False
    candidate_meta = {"path": str(args.candidate.resolve()), "sha256": None}

    try:
        payload = load_json(args.payload)
        manifest = load_json(args.assembly_manifest)
        candidate = normalize_line_endings(read_text(args.candidate))
        candidate_meta["sha256"] = sha256_text(candidate)
        template, template_meta = fetch_template(args.template_url, args.template_file)

        record(
            checks,
            violations,
            "assembly manifest contract",
            manifest.get("schema_version") == "gld-harmonization-assembly-draft-1"
            and manifest.get("status") == "assembled",
            "Invalid assembly manifest.",
        )
        record(
            checks,
            violations,
            "same live template as assembly",
            manifest.get("template", {}).get("sha256") == template_meta["sha256"],
            "The live template changed after assembly; reassemble before review.",
        )
        record(
            checks,
            violations,
            "payload unchanged since assembly",
            manifest.get("payload", {}).get("sha256") == sha256_json(payload),
            "The block payload changed after assembly.",
        )
        record(
            checks,
            violations,
            "candidate unchanged since assembly",
            manifest.get("candidate", {}).get("sha256") == sha256_text(candidate),
            "The candidate changed after assembly.",
        )

        expected = assemble_template(template, payload)
        record(
            checks,
            violations,
            "deterministic template projection",
            candidate == expected,
            "Candidate differs from deterministic template-plus-payload assembly.",
        )

        template_tags = validate_tag_structure(template)
        candidate_tags = validate_tag_structure(candidate)
        record(
            checks,
            violations,
            "all tags closed, matched, and unique",
            candidate_tags["passed"],
            "Invalid tags: " + "; ".join(candidate_tags["violations"]),
        )
        record(
            checks,
            violations,
            "canonical variable-tag order",
            candidate_tags["ordinary_order"] == template_tags["ordinary_order"],
            "Variable-tag order differs from the live template.",
        )
        record(
            checks,
            violations,
            "canonical section order and headings",
            section_headings(candidate) == section_headings(template),
            "Section order or headings differ from the live template.",
        )
        record(
            checks,
            violations,
            "immutable Section 9",
            section_text(candidate, 9) == section_text(template, 9),
            "Section 9 differs from the live template.",
        )

        authorized = {row["target"] for row in payload["blocks"]}
        formatted, changes = format_presentation(candidate, template, authorized)
        before_fingerprint = executable_fingerprint(candidate)
        after_fingerprint = executable_fingerprint(formatted)
        record(
            checks,
            violations,
            "formatting preserves executable logic",
            before_fingerprint == after_fingerprint,
            "Executable fingerprint changed during presentation formatting.",
        )
        record(
            checks,
            violations,
            "formatting changes only authorized block interiors",
            immutable_projection(candidate, authorized)
            == immutable_projection(formatted, authorized),
            "Presentation formatting changed an immutable template region.",
        )

        formatted_tags = validate_tag_structure(formatted)
        record(
            checks,
            violations,
            "formatting preserves structural invariants",
            formatted_tags["passed"]
            and formatted_tags["ordinary_order"] == template_tags["ordinary_order"]
            and section_headings(formatted) == section_headings(template)
            and section_text(formatted, 9) == section_text(template, 9),
            "Formatting altered tags, sections, or Section 9.",
        )

        production_parent = args.production_program.parent
        other_programs = (
            [
                path
                for path in production_parent.glob("*.do")
                if path.resolve() != args.production_program.resolve()
            ]
            if production_parent.exists()
            else []
        )
        record(
            checks,
            violations,
            "sole production program",
            not other_programs,
            "Other production .do files exist: "
            + ", ".join(path.name for path in other_programs),
        )
        if violations:
            raise ContractError("Review checks failed")

        if args.production_program.exists():
            backup_path = args.out_dir / f"{args.survey_prefix}_Pre_Format.do"
            atomic_write(backup_path, read_text(args.production_program))
            backup = str(backup_path.resolve())
        atomic_write(args.production_program, formatted)

        promoted = True
        review = {
            "schema_version": "gld-format-review-draft-1",
            "status": "passed",
            "template": template_meta,
            "payload": {
                "path": str(args.payload.resolve()),
                "sha256": sha256_json(payload),
            },
            "candidate": candidate_meta,
            "executable_fingerprints": {
                "before": before_fingerprint,
                "after": after_fingerprint,
            },
            "presentation_changes": changes,
            "checks": checks,
            "violations": [],
            "promotion": {
                "promoted": True,
                "production_program": str(args.production_program.resolve()),
                "backup": backup,
                "sha256": sha256_text(formatted),
            },
        }
    except (
        ContractError,
        OSError,
        json.JSONDecodeError,
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
    ) as exc:
        if not violations:
            violations.append(str(exc))
        review = {
            "schema_version": "gld-format-review-draft-1",
            "status": "failed",
            "template": template_meta,
            "candidate": candidate_meta,
            "presentation_changes": changes,
            "checks": checks,
            "violations": violations,
            "promotion": {
                "promoted": False,
                "production_program": str(args.production_program.resolve()),
                "backup": backup,
                "sha256": None,
            },
        }

    try:
        atomic_write(
            args.out_dir / f"{args.survey_prefix}_Format_Review.json",
            json.dumps(review, indent=2, ensure_ascii=False) + "\n",
        )
        atomic_write(
            args.out_dir / f"{args.survey_prefix}_Format_Review.md",
            render_memo(review),
        )
    except OSError as exc:
        print(f"REVIEW ARTIFACT WRITE FAILED: {exc}", file=sys.stderr)
        return 2
    if not promoted:
        print("FORMAT REVIEW FAILED: production program unchanged", file=sys.stderr)
        return 2
    print(f"FORMAT REVIEW PASSED: {args.production_program}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
