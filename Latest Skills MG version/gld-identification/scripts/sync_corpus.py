#!/usr/bin/env python3
"""Sync the canonical GLD corpus from GitHub `main` into a local cache.

Option A: GitHub `main` is the source of truth; this caches it locally so the
deterministic, read-only corpus-learning query (``query_corpus_by_tag.py``) can
scan it quickly and offline between syncs.

It uses a blobless, shallow, sparse clone of only the ``GLD/`` tree of
``worldbank/gld`` so the cache stays small.

Usage
-----
    py gld-identification/scripts/sync_corpus.py             # first run clones; later runs update
    py gld-identification/scripts/sync_corpus.py --cache-dir <dir>

Then query with ``--gld-root <cache-dir>/GLD``. The query's normal default is
the accepted workspace snapshot at top-level ``GLD/``; syncing is optional
and must be explicitly authorized.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = "https://github.com/worldbank/gld.git"
BRANCH = "main"
SPARSE_PATH = "GLD"


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def capture(cmd: list[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def sync(cache_dir: Path, repo: str, branch: str) -> Path:
    if not (cache_dir / ".git").exists():
        cache_dir.parent.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--filter=blob:none", "--no-checkout", "--depth", "1",
             "--branch", branch, repo, str(cache_dir)])
        run(["git", "-C", str(cache_dir), "sparse-checkout", "init", "--cone"])
        run(["git", "-C", str(cache_dir), "sparse-checkout", "set", SPARSE_PATH])
        run(["git", "-C", str(cache_dir), "checkout", branch])
    else:
        run(["git", "-C", str(cache_dir), "fetch", "--filter=blob:none", "--depth", "1", "origin", branch])
        run(["git", "-C", str(cache_dir), "reset", "--hard", f"origin/{branch}"])

    sha = capture(["git", "-C", str(cache_dir), "rev-parse", "HEAD"])
    (cache_dir / "CORPUS_VERSION.txt").write_text(
        f"repo: {repo}\nbranch: {branch}\ncommit: {sha}\n", encoding="utf-8")

    corpus_root = cache_dir / SPARSE_PATH
    print(f"\nCorpus root: {corpus_root}")
    print(f"Commit:      {sha}")
    if not corpus_root.exists():
        print("WARNING: GLD/ not present after sparse checkout.", file=sys.stderr)
    return corpus_root


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Sync the canonical GLD corpus (main) into a local cache.")
    p.add_argument("--cache-dir", type=Path, default=Path("gld-identification/corpus_cache"),
                   help="Local cache directory for the sparse GLD clone.")
    p.add_argument("--repo", default=REPO, help="Corpus git repository URL.")
    p.add_argument("--branch", default=BRANCH, help="Branch treated as canonical.")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    try:
        sync(args.cache_dir, args.repo, args.branch)
    except FileNotFoundError:
        print("ERROR: git not found on PATH. Install Git to sync the corpus.", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"ERROR: git command failed (exit {exc.returncode}).", file=sys.stderr)
        return exc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
