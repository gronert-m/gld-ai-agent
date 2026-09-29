"""Create structural issue-pattern summaries for an audit or sample run."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
PROJECT_ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT_ROOT))
from core.issue_analysis import analyze
def write_jsonl(path:Path, rows:list[dict])->None: path.write_text("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows),encoding="utf-8")
def main()->int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("--run-dir",type=Path,required=True); parser.add_argument("--max-examples",type=int,default=3); args=parser.parse_args(); run=args.run_dir.resolve()
    summary,examples=analyze(run,args.max_examples); (run/"issue_pattern_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"); write_jsonl(run/"issue_pattern_examples.jsonl",examples)
    print(f"Grouped {sum(item['count'] for item in summary)} issue(s) into {len(summary)} structural pattern(s).")
    return 0
if __name__=="__main__":raise SystemExit(main())
