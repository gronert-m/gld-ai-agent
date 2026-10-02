"""Validate the current corpus against the latest persisted GitHub catalog."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from core.parser_core import DEFAULT_OUTPUT
from core.validation_core import validate_corpus
from core.run_log import write_run_log

def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--catalog", type=Path, default=PROJECT_ROOT / "data" / "catalogs" / "gld_do_catalog_current.jsonl")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data" / "reports" / "validation")
    args = parser.parse_args()
    args.corpus = args.corpus.resolve()
    args.catalog = args.catalog.resolve()
    args.output_dir = args.output_dir.resolve()
    summary, failures = validate_corpus(args.corpus, args.catalog)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "corpus_validation.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_jsonl(args.output_dir / "corpus_validation_failures.jsonl", failures)
    log = write_run_log(PROJECT_ROOT, "validate", summary["status"], inputs={"corpus": str(args.corpus), "catalog": str(args.catalog)}, outputs=[str((args.output_dir / "corpus_validation.json").relative_to(PROJECT_ROOT))], metrics=summary)
    print(f"Validation {summary['status']}: {summary['records_checked']} record(s), {summary['failures']} failure(s). Log: {log}")
    return 0 if summary["status"] == "passed" else 1
if __name__ == "__main__": raise SystemExit(main())


