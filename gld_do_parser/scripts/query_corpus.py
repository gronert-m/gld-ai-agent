"""Search the GLD JSONL corpus from the command line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from core.corpus_query import search_blocks
from core.parser_core import DEFAULT_OUTPUT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True, help="Exact GLD block name, for example lstatus.")
    parser.add_argument("--country")
    parser.add_argument("--year", type=int)
    parser.add_argument("--survey")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--format", choices=["summary", "jsonl"], default="summary")
    args = parser.parse_args()

    blocks = search_blocks(args.corpus, name=args.name, country=args.country, year=args.year, survey=args.survey)
    if args.format == "jsonl":
        for block in blocks:
            print(json.dumps(block, ensure_ascii=False))
    else:
        print(f"{len(blocks)} block(s) found")
        for block in blocks:
            print(f"{block['country']} | {block['year']} | {block['survey']} | {block['harmonization_version']} | lines {block['start_line']}-{block['end_line']} | {block['parse_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
