#!/usr/bin/env python3
"""Ask another machine to run a pipeline command, through git.

    python3 request_run.py "C:/path/to/THA_2003_LFS" --note "shakedown"

Writes one request file under runs/requests/, commits it, and pushes.
The other machine's watcher (watch_and_run.py) pulls, runs the command
there, and pushes the console output and the run logs back under
runs/results/<id>/. Pull a few minutes later and read what happened.

The survey path is a path ON THE MACHINE THAT RUNS, not on this one.

A requested run has no keyboard. Paid steps and workbook changes require
explicit consent recorded in the request; unanswered interactive questions
still decline their actions. For harmonization-prep, --allow-billable
labels admits --profile and --labels-live, and --allow-file-change admits
--fresh-workbook and --apply-proposed-labels. The label proposals that
--allow-billable labels admits send the model up to 40 distinct observed
values of each variable that needs a label, with its name and its current
label.

harmonization-diagnose is free and reads only. It prints the chain status,
every failed section attempt with its last requests, every failed variable
card's reason, and the last 40 request-log lines. It needs no consent:

    python3 request_run.py "C:/path/to/THA_2003_LFS" --command harmonization-diagnose

setup-harmonization-2 is free. It makes or updates the harmonization-2
checkout beside the laptop repository and points the harmonization
launcher at it. The survey slot is optional; a folder there gets its
plan page shown with the input closed.

fastapi-check is free and changes nothing on the laptop. It checks the
proxy, the package index and outbound HTTPS. With --arg=--install it also
runs a small FastAPI server on 127.0.0.1 from a temporary Python
environment, which it deletes at the end. The survey slot must be a
folder that exists, but the check does not read it.

kb-dry-run is free and changes no survey file. It runs the dry run of the
knowledge-base change tool (kb_change.py --dry-run) in the harmonization-2
checkout: one INVENTED change, the whole chain of checks, no push and no
pull request. The survey slot must be a folder that exists, but the dry
run does not read it.

calc-check is free and changes no survey file. It times the calculation of
the newest installed release (run_calculation) on the assembled.dta of the
survey, in four ways, and returns only timings, statuses and step names.
It writes only a temporary copy of the file, which it deletes at the end:

    python3 request_run.py "C:/path/to/GHA_2025_QLFS" --command calc-check

read-check is free and changes no survey file. It tries each read of the
assembled.dta of the survey that the installed release can use, and it
finds the header text that is not valid UTF-8. It returns only statuses,
times, error types, Unicode error parts, code places, variable names,
part names, counts and byte values. It shows no label text and no data
value. It reads the file in place and makes no copy:

    python3 request_run.py "C:/path/to/GHA_2025_QLFS" --command read-check

survey-scribe-check is free and writes no file. The survey slot is a
questionnaire PDF, or a folder (the check uses the first PDF in it and
names it). It prints the Python and the versions of the PDF packages, the
PDF model folder and each expected file, the import of torch, and one
conversion of the PDF with the Docling converter of Survey Scribe in its
own process. A failed conversion shows its full traceback:

    python3 request_run.py "C:/path/to/questionnaire.pdf" --command survey-scribe-check

survey-scribe is paid. It runs Survey Scribe through mAI Factory on each
questionnaire PDF under the folder (<CCC>/<YEAR>/<file>.pdf), round-robin
across countries with the newest year first. It writes the SVIS into
<pdf folder>/survey-scribe/ and sends a copy under artifacts/<CCC>/<YEAR>/.
It needs --allow-billable survey-scribe. The flags --workers=N (default 3),
--deadline=HH:MM (default 23:40), --limit=N, --max-output-tokens=N
(default 32768) and --redo set the pace and the size:

    python3 request_run.py "C:/path/to/Questionnaire_compilation" --command survey-scribe --allow-billable survey-scribe --arg=--limit=40

answer-key is billable. It makes an answer key (an SVIS) for each
questionnaire PDF under <CCC>/<YEAR>/ of the survey folder, with the SVIS
harness of the Survey Scribe fork and mAI Factory. It sends the page text and
the page images of each PDF to mAI Factory. The watcher refuses it without
--allow-billable answer-key. --arg=--workers=N (default 2),
--arg=--deadline=HH:MM (default 23:40, laptop time), --arg=--limit=N and
--arg=--redo change the batch. Each PDF writes <pdf folder>/answer-key/ on
the laptop. The SVIS, the run record and the person queue ride back under
artifacts/<CCC>/<YEAR>/<pdf stem>/answer-key/:

    python3 request_run.py "C:/path/to/Questionnaire_compilation" --command answer-key --allow-billable answer-key --arg=--limit=4
"""
from __future__ import annotations

import argparse
import getpass
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REQUESTS = REPO / "runs" / "requests"

# The only commands a request may name. The watcher enforces the same
# list; everything else is refused there too.
COMMANDS = ("harmonization-readiness", "harmonization-prep",
            "harmonization", "harmonization-diagnose",
            "survey-board",
            "setup-shortcuts", "set-watch-interval", "setup-diagnostics", "setup-quiet-tasks",
            "setup-harmonization-2",
            "verify-folder-alias", "profile-identity-check",
            "fastapi-check", "kb-dry-run", "calc-check", "read-check",
            "survey-scribe-check", "survey-scribe",
            "answer-key")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey", help="Survey folder path ON THE RUNNING "
                                       "machine (quote Windows paths). "
                                       "For survey-board, give the "
                                       "contributor root that holds the "
                                       "surveys.")
    parser.add_argument("--command", default="harmonization-readiness",
                        choices=COMMANDS)
    parser.add_argument("--arg", action="append", default=[],
                        help="Extra flag for the command (repeatable), "
                             "e.g. --arg=--no-docs or --arg=--profiles-only.")
    parser.add_argument("--note", default="", help="Why this run, in words.")
    parser.add_argument("--allow-billable", action="append", default=[],
                        choices=["labels", "harmonization", "survey-scribe",
                                 "answer-key"],
                        help="Record YOUR consent for a billable step in "
                             "the request itself (repeatable). The watcher "
                             "then accepts the matching flag; without this "
                             "the flag is refused there. 'labels' admits "
                             "--labels-live and --profile. The label "
                             "proposals send the model up to 40 distinct "
                             "observed values of each variable that needs "
                             "a label, with its name and its current label. "
                             "'harmonization' admits the billable steps of "
                             "the harmonization chain: the encoder pages "
                             "to the gateway, and the section and variable "
                             "model calls. 'survey-scribe' admits the paid "
                             "Survey Scribe batch: the text of each "
                             "questionnaire PDF goes to mAI Factory. 'answer-key' admits "
                             "the command answer-key: the SVIS harness "
                             "sends the pages of each questionnaire PDF "
                             "(text and images) to mAI Factory.")
    parser.add_argument("--allow-file-change", action="append", default=[],
                        choices=["fresh-workbook", "apply-proposed-labels"],
                        help="record consent for the matching prep workbook flag. "
                             "fresh-workbook discards old workbook labels/reviews; "
                             "apply-proposed-labels fills empty workbook label cells "
                             "and writes variable_labels.do while retaining proposal "
                             "provenance. Never changes raw data")
    parser.add_argument("--no-push", action="store_true",
                        help="Write the request file only; commit and push "
                             "by hand.")
    args = parser.parse_args(argv)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_id = f"{stamp}-{args.command}"
    REQUESTS.mkdir(parents=True, exist_ok=True)
    path = REQUESTS / f"{run_id}.json"
    path.write_text(json.dumps({
        "id": run_id,
        "command": args.command,
        "survey": args.survey,
        "args": list(args.arg),
        "note": args.note,
        "billable_ok": list(args.allow_billable),
        "file_changes_ok": list(args.allow_file_change),
        "requested_by": getpass.getuser(),
        "requested_at": datetime.now(timezone.utc).isoformat(),
    }, indent=2) + "\n", encoding="utf-8")
    print(f"request written: {path.relative_to(REPO)}")
    if args.allow_billable:
        print("this request AUTHORIZES billable model calls for: "
              + ", ".join(args.allow_billable)
              + ". The consent is recorded in the request under your name.")
    if args.allow_file_change:
        print("this request AUTHORIZES workbook changes: "
              + ", ".join(args.allow_file_change))
    if args.no_push:
        print("not pushed (--no-push). Commit and push it yourself.")
        return 0
    for command in (["git", "add", str(path)],
                    ["git", "commit", "-m", f"Request run {run_id}"],
                    ["git", "push"]):
        result = subprocess.run(command, cwd=REPO)
        if result.returncode != 0:
            print(f"stopped: {' '.join(command)} exited "
                  f"{result.returncode}. Fix and push by hand.",
                  file=sys.stderr)
            return 1
    print(f"pushed. The watcher runs it on its next tick; results will "
          f"appear under runs/results/{run_id}/ after a git pull.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
