"""Evaluate reproducible quality gates for one completed synchronization run."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from core.quality_gates import evaluate_run
from core.run_log import write_run_log
def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--max-issues", type=int, default=0)
    parser.add_argument("--min-segments-per-file", type=int, default=1)
    args=parser.parse_args(); args.run_dir=args.run_dir.resolve()
    result=evaluate_run(args.run_dir, max_issues=args.max_issues, min_segments_per_file=args.min_segments_per_file)
    output=args.run_dir / "quality_gate.json"; output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    log=write_run_log(PROJECT_ROOT, "quality_gate", result["status"], inputs={"run_dir":str(args.run_dir)}, outputs=[str(output.relative_to(PROJECT_ROOT))], metrics={"files_checked":result["files_checked"],"failures":len(result["failures"])})
    print(f"Quality gate {result['status']}: {result['files_checked']} file(s), {len(result['failures'])} failure(s). Log: {log}")
    return 0 if result["status"] == "passed" else 1
if __name__=="__main__": raise SystemExit(main())
