#!/usr/bin/env python3
"""One command for the whole readiness pipeline.

    harmonization-readiness <survey folder>

The survey folder is the container that holds the raw and harmonized pair,
for example GEO_2024_LFS with GEO_2024_LFS_V01_M and
GEO_2024_LFS_V01_M_A_GLD inside it. That is the same folder data-check takes.

Runs the checks on one survey, in order, and then opens the chat over the
results:

  1. data-check      compares the dataset copies, reports what needs converting
  2. doc-review      names and files the documents (only when a model backend
                     is available; see --docs-live below)
  3. the chat        a conversation over everything the checks wrote, with
                     read-only tools that can open the survey's own files

Everything the run produces lands in ONE place inside the survey:

    <survey>/Work/harmonization-readiness/
        metadata/    data-check reports, and the chat's proposals log
        docreview/   doc-review outputs, when that step ran

If the survey folder has no Work folder yet, it is created. Nothing is ever
written into the Data or Doc folders.

The doc-review step calls a classifier model, and today that classifier speaks
the Anthropic protocol only, not the bank gateway. So doc-review runs only
with --docs-live (which needs ANTHROPIC_API_KEY); otherwise the step is
skipped with a message and the chat simply has no document reports to read.
Porting the classifier to the bank gateway is future work.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
OUT_DIRNAME = "harmonization-readiness"


def find_work_folder(survey: Path) -> Path:
    """The Work folder the outputs belong in, created when missing.

    By GLD convention Work lives in the harmonized *_A_GLD folder, so that is
    looked for first. A survey without one falls back to <survey>/Work, which
    keeps the command usable on a half-built folder.
    """
    harm = sorted(p for p in survey.iterdir()
                  if p.is_dir() and p.name.endswith("_A_GLD"))
    if harm:
        work = harm[-1] / "Work"
    else:
        work = survey / "Work"
    work.mkdir(parents=True, exist_ok=True)
    return work


def run_step(title: str, cmd: list[str]) -> int:
    print(f"\n=== {title} ===")
    print("   " + " ".join(str(part) for part in cmd))
    result = subprocess.run([sys.executable, *cmd])
    if result.returncode != 0:
        print(f"   {title} exited with code {result.returncode}.")
    return result.returncode


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey container folder, e.g. GEO_2024_LFS "
                             "(holding the *_M and *_A_GLD pair)")
    parser.add_argument("--docs-live", action="store_true",
                        help="also run doc-review against the live classifier "
                             "(needs ANTHROPIC_API_KEY; not the bank gateway)")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the checks and stop; do not open the chat")
    parser.add_argument("--provider", choices=("company", "anthropic"),
                        default="company", help="which model answers the chat")
    args = parser.parse_args()

    survey = args.survey_dir.resolve()
    if not survey.is_dir():
        sys.exit(f"not a folder: {survey}")

    out_root = find_work_folder(survey) / OUT_DIRNAME
    metadata_dir = out_root / "metadata"
    docreview_dir = out_root / "docreview"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    # -- step 1: data-check (no model, runs everywhere) --------------------
    code = run_step(
        "data-check",
        [str(CODES / "datacheck" / "data_check.py"), str(survey),
         "--metadata-dir", str(metadata_dir)],
    )
    if code != 0:
        print("data-check failed; the chat can still open whatever reports "
              "exist, but fix the failure first if this is unexpected.")

    # -- step 2: doc-review (needs a model backend) ------------------------
    doc_dir = None
    for candidate in (*sorted(survey.glob("*_M/Doc")), survey / "Doc",
                      *sorted(survey.glob("*/Doc"))):
        if candidate.is_dir():
            doc_dir = candidate
            break

    ran_docs = False
    if doc_dir is None:
        print("\n=== doc-review === skipped: no Doc folder found in this survey.")
    elif not args.docs_live:
        print("\n=== doc-review === skipped: needs a model backend. The "
              "classifier speaks the Anthropic protocol today, not the bank "
              "gateway. Run again with --docs-live and ANTHROPIC_API_KEY set "
              "to include it.")
    elif not os.environ.get("ANTHROPIC_API_KEY"):
        print("\n=== doc-review === skipped: --docs-live was given but "
              "ANTHROPIC_API_KEY is not set, and running without it would "
              "fail after the packets are built. Set the key and run again.")
    else:
        # Without an explicit config, run_read_path runs in FIXTURE mode,
        # which replays canned test answers. Real documents must never meet
        # canned answers, so --docs-live writes a live-mode config pointing
        # at the committed prompt, and passes it explicitly.
        docreview_dir.mkdir(parents=True, exist_ok=True)
        live_config = docreview_dir / "live_config.yaml"
        prompt_path = (CODES / "docreview" / "classifier_prompt.txt").resolve()
        live_config.write_text(
            "mode: live\n"
            "prompt:\n"
            f"  path: \"{prompt_path}\"\n"
        )
        code = run_step(
            "doc-review",
            [str(CODES / "docreview" / "run_read_path.py"),
             "--doc-dir", str(doc_dir), "--out", str(docreview_dir),
             "--model-config", str(live_config)],
        )
        ran_docs = code == 0

    # -- step 3: the chat --------------------------------------------------
    if args.no_chat:
        print(f"\nDone. Reports are under {out_root}")
        return
    print("\n=== readiness chat ===")
    chat_cmd = [
        sys.executable, str(HERE / "readiness_chat.py"),
        "--data", str(metadata_dir),
        "--survey", str(survey),
        "--provider", args.provider,
    ]
    if ran_docs:
        chat_cmd += ["--docs", str(docreview_dir)]
    raise SystemExit(subprocess.run(chat_cmd).returncode)


if __name__ == "__main__":
    main()
