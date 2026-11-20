#!/usr/bin/env python3
"""Ask another machine to run a pipeline command, through git.

    python3 request_run.py "C:/path/to/THA_2003_LFS" --note "shakedown"

Writes one request file under runs/requests/, commits it, and pushes.
The other machine's watcher (watch_and_run.py) pulls, runs the command
there, and pushes the console output and the run logs back under
runs/results/<id>/. Pull a few minutes later and read what happened.

The survey path is a path ON THE MACHINE THAT RUNS, not on this one.

The default command is harmonization-prep. The old name
harmonization-readiness is now a part of harmonization-prep. A request
for the old name prints a notice and sends nothing.

A requested run has no keyboard. Paid steps and workbook changes require
explicit consent recorded in the request; unanswered interactive questions
still decline their actions. For harmonization-prep, --allow-billable
labels admits --profile and --labels-live, and --allow-file-change admits
--fresh-workbook and --apply-proposed-labels. The label proposals that
--allow-billable labels admits send the model up to 40 distinct observed
values of each variable that needs a label, with its name and its current
label. --allow-billable data-prep admits --classify-live and
--assemble-live. The dataset classification and the key search send the
model file names, variable names, labels and counts, and no data value.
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
            "survey-board",
            "setup-shortcuts", "set-watch-interval", "setup-diagnostics", "setup-quiet-tasks",
            "verify-folder-alias", "profile-identity-check")

# The old name of harmonization-prep. It stays in COMMANDS because the
# watcher still knows it: a request that an older copy of this script
# wrote gets the notice from the other machine. This script sends no
# request for it.
RETIRED_COMMAND = "harmonization-readiness"
RETIRED_NOTICE = (
    "harmonization-readiness is now a part of harmonization-prep. "
    "No request was sent.\n"
    'Send: request_run.py "<survey folder on the laptop>" '
    "--command harmonization-prep")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey", help="Survey folder path ON THE RUNNING "
                                       "machine (quote Windows paths). "
                                       "For survey-board, give the "
                                       "contributor root that holds the "
                                       "surveys.")
    parser.add_argument("--command", default="harmonization-prep",
                        choices=COMMANDS,
                        help="The command to run on the other machine. "
                             "The default is harmonization-prep. A "
                             "request for the old name "
                             "harmonization-readiness sends nothing.")
    parser.add_argument("--arg", action="append", default=[],
                        help="Extra flag for the command (repeatable), "
                             "e.g. --arg=--no-docs or --arg=--profiles-only.")
    parser.add_argument("--note", default="", help="Why this run, in words.")
    parser.add_argument("--allow-billable", action="append", default=[],
                        choices=["labels", "data-prep"],
                        help="Record YOUR consent for a billable step in "
                             "the request itself (repeatable). The watcher "
                             "then accepts the matching flag; without this "
                             "the flag is refused there. 'labels' admits "
                             "--labels-live and --profile. The label "
                             "proposals send the model up to 40 distinct "
                             "observed values of each variable that needs "
                             "a label, with its name and its current label. "
                             "'data-prep' admits --classify-live and "
                             "--assemble-live. The classification and the "
                             "key search send the model file names, "
                             "variable names, labels and counts, and no "
                             "data value.")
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
    if args.command == RETIRED_COMMAND:
        # The exit code is 2, so a caller that checks the code sees that
        # no request left.
        print(RETIRED_NOTICE)
        return 2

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
