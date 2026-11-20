#!/usr/bin/env python3
"""Index GLD harmonization Stata blocks by template tag for corpus inspection.

The index is a deterministic precedent lookup. It does not decide mappings; it
helps agents find comparable historical code blocks without reading the entire
GLD corpus into context. Step 4 canonical selection and comparison are implemented
by `gld-prior-harmonization-comparison`, not by this utility.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

OPEN_TAG = re.compile(r"^\s*\*<_(?!%)([A-Za-z0-9][A-Za-z0-9_]*?)_>\s*$", re.MULTILINE)
CLOSE_TEMPLATE = r"^\s*\*</_{tag}_>\s*$"


def read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def stable_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", errors="replace")).hexdigest()[:12]


def infer_survey_id(path: Path) -> dict[str, str]:
    parts = path.parts
    country = ""
    for idx, part in enumerate(parts):
        if part == "GLD" and idx + 1 < len(parts):
            candidate = parts[idx + 1]
            if len(candidate) == 3 and candidate.isupper():
                country = candidate
                break
    if not country:
        for part in parts:
            if len(part) == 3 and part.isupper() and part != "GLD":
                country = part
                break
    stem = path.stem
    year_match = re.search(r"(?:^|_)(19\d{2}|20\d{2})(?:_|$)", stem)
    survey = ""
    year = year_match.group(1) if year_match else ""
    if year:
        bits = stem.split("_")
        try:
            idx = bits.index(year)
            if idx + 1 < len(bits):
                survey = bits[idx + 1]
        except ValueError:
            pass
    return {"countrycode": country, "year": year, "survey": survey, "file_stem": stem}


def extract_blocks(text: str, target_filter: str | None = None) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    matches = list(OPEN_TAG.finditer(text))
    for match in matches:
        tag = match.group(1)
        if target_filter and tag != target_filter:
            continue
        close_re = re.compile(CLOSE_TEMPLATE.format(tag=re.escape(tag)), re.MULTILINE)
        close = close_re.search(text, match.end())
        if not close:
            continue
        block_text = text[match.start(): close.end()]
        blocks.append({
            "target": tag,
            "start": match.start(),
            "end": close.end(),
            "n_lines": block_text.count("\n") + 1,
            "hash": stable_hash(block_text),
            "preview": "\n".join(block_text.splitlines()[:20]),
        })
    return blocks


def build_index(root: Path, max_examples: int, target_filter: str | None = None, country_filter: str | None = None) -> dict[str, Any]:
    files = sorted(root.rglob("*.do"), key=lambda p: str(p).lower())
    by_target: dict[str, list[dict[str, Any]]] = defaultdict(list)
    file_count = 0
    block_count = 0
    for path in files:
        lower_parts = {part.lower() for part in path.parts}
        if "programs" not in lower_parts:
            continue
        text = read_text(path)
        if target_filter and f"*<_{target_filter}_>" not in text:
            continue
        blocks = extract_blocks(text, target_filter)
        if not blocks:
            continue
        survey_id = infer_survey_id(path)
        if country_filter and survey_id.get("countrycode") != country_filter:
            continue
        file_count += 1
        rel = path.relative_to(root).as_posix()
        for block in blocks:
            block_count += 1
            target = block.pop("target")
            entry = {"path": rel, **survey_id, **block}
            by_target[target].append(entry)

    targets: dict[str, Any] = {}
    for target, entries in sorted(by_target.items()):
        country_counts = Counter(e.get("countrycode", "") for e in entries)
        survey_counts = Counter(e.get("survey", "") for e in entries)
        targets[target] = {
            "n_blocks": len(entries),
            "countries": dict(sorted(country_counts.items())),
            "surveys": dict(sorted(survey_counts.items())),
            "examples": entries[:max_examples],
        }

    return {
        "schema_version": "gld-precedent-index-draft-1",
        "root": str(root),
        "n_files_with_blocks": file_count,
        "n_blocks": block_count,
        "n_targets": len(targets),
        "targets": targets,
    }


def filter_index(index: dict[str, Any], target: str | None, country: str | None, max_examples: int) -> dict[str, Any]:
    targets = index["targets"]
    selected: dict[str, Any] = {}
    for key, value in targets.items():
        if target and key != target:
            continue
        examples = value["examples"]
        if country:
            examples = [e for e in examples if e.get("countrycode") == country]
        selected[key] = {**value, "examples": examples[:max_examples]}
    return {**index, "targets": selected, "n_targets": len(selected)}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Index tagged blocks in prior GLD harmonization do-files.")
    parser.add_argument("--gld-root", type=Path, default=Path("GLD"), help="Path to GLD corpus root.")
    parser.add_argument("--out", type=Path, help="Optional JSON output path.")
    parser.add_argument("--target", help="Optional target variable tag to print/filter.")
    parser.add_argument("--country", help="Optional ISO3 country filter for examples.")
    parser.add_argument("--max-examples", type=int, default=5, help="Examples retained per target.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    index = build_index(args.gld_root, args.max_examples, args.target, args.country)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(index, indent=2), encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(json.dumps(index, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())




