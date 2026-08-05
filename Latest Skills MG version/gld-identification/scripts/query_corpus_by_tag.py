#!/usr/bin/env python3
"""Deterministic, read-only corpus-learning query for GLD identification (Step 2).

Given a template variable tag (e.g. ``lstatus``), report how that variable has
been coded across the published GLD corpus, reading ONLY the canonical latest
version of each ``CCC_YYYY_SURV`` survey.

This is ADVISORY learning, not authority. It never selects a mapping. It is meant
to be consulted only when a concept decision would otherwise be low-confidence, so
an agent can understand the range of past approaches before deciding from the
survey's own evidence.

Canonical latest per survey
---------------------------
For each ``CCC_YYYY_SURV`` group, pick the version with the highest ``vermast``
(``V##_M``) first, then the highest ``veralt`` (``V##_A``). Comparison is
case-insensitive because folder/file casing in the corpus is inconsistent
(e.g. ``..._v01_M_v01_A_GLD``). Only ``_A_GLD`` harmonizations are considered;
``_A_I2D2`` and bare ``_M`` master folders are ignored.

The corpus is a local cache of the canonical ``main`` branch of
``github.com/worldbank/gld`` (``GLD/`` tree), refreshed by ``sync_corpus.py``.
GitHub is the source of truth; the cache makes scans fast and offline.

Usage
-----
    py query_corpus_by_tag.py --tag lstatus --country BOL --survey ECE --max-examples 5

The default corpus root is the accepted workspace snapshot at top-level GLD/.
Use sync_corpus.py only for an explicitly authorized refresh.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# Open tag on its own line; allow trailing comments after the tag.
CLOSE_TEMPLATE = r"^\s*\*</_{tag}_>\s*$"
# versiondir suffix, matched against the lowercased directory name.
VERSION_RE = re.compile(r"_v(\d+)_m_v(\d+)_a_gld$")


def read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def parse_version(versiondir_name: str) -> tuple[int, int] | None:
    """Return (vermast, veralt) or None if not an _A_GLD harmonization folder."""
    m = VERSION_RE.search(versiondir_name.lower())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def parse_group(group_name: str) -> dict[str, str]:
    bits = group_name.split("_")
    return {
        "countrycode": bits[0] if bits else "",
        "year": bits[1] if len(bits) > 1 else "",
        "survey": "_".join(bits[2:]) if len(bits) > 2 else "",
    }


def canonical_latest(gld_root: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Map (country, group) -> record for the canonical latest _A_GLD version."""
    best: dict[tuple[str, str], dict[str, Any]] = {}
    for do_path in gld_root.rglob("*.do"):
        parents = do_path.parents
        if len(parents) < 4 or parents[0].name.lower() != "programs":
            continue
        version = parse_version(parents[1].name)
        if version is None:
            continue
        group = parents[2].name
        country = parents[3].name
        key = (country, group)
        cur = best.get(key)
        if cur is None or version > cur["version"]:
            best[key] = {
                "version": version,
                "versiondir": parents[1].name,
                "programs_dir": parents[0],
                **parse_group(group),
            }
    return best


def extract_block(text: str, tag: str) -> dict[str, Any] | None:
    open_re = re.compile(rf"^\s*\*<_{re.escape(tag)}_>", re.MULTILINE)
    m = open_re.search(text)
    if not m:
        return None
    close_re = re.compile(CLOSE_TEMPLATE.format(tag=re.escape(tag)), re.MULTILINE)
    close = close_re.search(text, m.end())
    if not close:
        return None
    block_text = text[m.start(): close.end()]
    return {"n_lines": block_text.count("\n") + 1, "code": block_text}


def find_tag_in_survey(record: dict[str, Any], tag: str) -> dict[str, Any] | None:
    programs_dir: Path = record["programs_dir"]
    for do_path in sorted(programs_dir.glob("*.do"), key=lambda p: str(p).lower()):
        block = extract_block(read_text(do_path), tag)
        if block:
            mast, alt = record["version"]
            return {
                "countrycode": record["countrycode"],
                "year": record["year"],
                "survey": record["survey"],
                "version": f"V{mast:02d}_M_V{alt:02d}_A_GLD",
                "path": do_path.name,
                "versiondir": record["versiondir"],
                **block,
            }
    return None


def example_sort_key(ex: dict[str, Any], country: str | None, survey: str | None):
    same_cc = bool(country) and ex["countrycode"].lower() == country.lower()
    same_sv = same_cc and bool(survey) and ex["survey"].lower() == survey.lower()
    tier = 0 if same_sv else (1 if same_cc else 2)
    try:
        year = -int(ex["year"])
    except (ValueError, TypeError):
        year = 0
    return (tier, year, ex["countrycode"], ex["survey"])


def query(gld_root: Path, tag: str, country: str | None, survey: str | None,
          max_examples: int) -> dict[str, Any]:
    if not gld_root.exists():
        print(f"WARNING: corpus root {gld_root} not found. Supply an accepted local "
              "snapshot or explicitly authorize a sync.",
              file=sys.stderr)
    surveys = canonical_latest(gld_root)
    examples: list[dict[str, Any]] = []
    for _key, record in surveys.items():
        hit = find_tag_in_survey(record, tag)
        if hit:
            examples.append(hit)
    examples.sort(key=lambda ex: example_sort_key(ex, country, survey))
    return {
        "schema_version": "gld-corpus-learning-draft-1",
        "tag": tag,
        "gld_root": str(gld_root),
        "target": {"countrycode": country, "survey": survey},
        "n_surveys_scanned": len(surveys),
        "n_with_tag": len(examples),
        "examples": examples[:max_examples],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read-only, advisory GLD corpus learning by template tag "
                    "(canonical latest version per survey only).")
    parser.add_argument("--gld-root", type=Path,
                        default=Path("GLD"),
                        help="Local GLD corpus snapshot (workspace top-level GLD/ by default).")
    parser.add_argument("--tag", required=True,
                        help="Template variable tag, e.g. lstatus, educat7.")
    parser.add_argument("--country", help="ISO3 of the survey being harmonized (prioritises examples).")
    parser.add_argument("--survey", help="Survey acronym being harmonized (prioritises examples).")
    parser.add_argument("--max-examples", type=int, default=5,
                        help="Maximum advisory examples returned.")
    parser.add_argument("--out", type=Path, help="Optional JSON output path.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = query(args.gld_root, args.tag, args.country, args.survey, args.max_examples)
    payload = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
