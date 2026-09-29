"""Group parser issues by normalized local tag structure."""
from __future__ import annotations
import json, re
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen
TAGISH = re.compile(r"(?:/\*)?\s*\*?\s*</?_?[^>\s]*>?\s*\*/?")
NAME = re.compile(r"(?<=<_)[A-Za-z0-9_ -]+(?=>)")
def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
def fetch(url: str) -> list[str]:
    request=Request(url,headers={"User-Agent":"gld-do-parser"})
    with urlopen(request,timeout=60) as response: return response.read().decode("utf-8",errors="replace").splitlines()
def normalize(line: str) -> str:
    text=" ".join(line.strip().split())
    return NAME.sub("<NAME>", text)
def nearest_tag(lines: list[str], start: int, step: int) -> str:
    index=start
    while 0 <= index < len(lines):
        line=lines[index]
        if "<_" in line or "</_" in line: return normalize(line)
        index += step
    return "<none>"
def analyze(run_dir: Path, max_examples: int=3) -> tuple[list[dict[str,Any]], list[dict[str,Any]]]:
    issues=read_jsonl(run_dir/"parsing_issues.jsonl")
    urls={row["path"]:row["raw_url"] for row in read_jsonl(run_dir/"catalog.jsonl")}
    paths=sorted({issue["source_path"] for issue in issues})
    with ThreadPoolExecutor(max_workers=16) as pool:
        cache=dict(pool.map(lambda path: (path, fetch(urls[path])), paths))
    groups: dict[str,list[dict[str,Any]]]=defaultdict(list)
    for issue in issues:
        path=issue["source_path"]
        lines=cache[path]; line_number=int(issue["line"]); index=max(0,line_number-1)
        here=normalize(lines[index]) if index < len(lines) else "<out-of-range>"
        previous=nearest_tag(lines,index-1,-1); following=nearest_tag(lines,index+1,1)
        signature=f"{issue['issue_type']} | prev={previous} | here={here} | next={following}"
        groups[signature].append({**issue,"signature":signature,"context":{"start_line":max(1,line_number-2),"end_line":min(len(lines),line_number+2),"lines":[{"line":n,"text":lines[n-1]} for n in range(max(1,line_number-2),min(len(lines),line_number+2)+1)]}})
    summary=[]; examples=[]
    for signature,items in sorted(groups.items(),key=lambda item:(-len(item[1]),item[0])):
        summary.append({"signature":signature,"issue_type":items[0]["issue_type"],"count":len(items),"source_files":len({item["source_path"] for item in items}),"suggested_review":"Assess this structural form once; promote only deterministic, minimally corrective patterns to a rule."})
        examples.extend(items[:max_examples])
    return summary,examples


