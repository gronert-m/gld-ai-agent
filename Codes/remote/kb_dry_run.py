#!/usr/bin/env python3
"""kb-dry-run: the free laptop proof of the knowledge-base change tool.

    python kb_dry_run.py ["<survey folder>"]

The mailbox command "kb-dry-run" runs this script on the laptop. The
watcher passes the request's survey slot as the argument, and the script
does not read it.

The script runs Codes/harmonization/kb_change.py --dry-run of the
harmonization-2 checkout beside this repository (<repository>-h2, the
checkout of setup-harmonization-2). The dry run drafts one INVENTED
knowledge-base change in a separate worktree, runs the whole free chain
of checks, and prints the panel, the times, the checks of the generated
files and whether the GitHub sign-in can open a pull request. It pushes
nothing, opens no pull request and makes no model call.

Added (2026-10-09, step K4 of the knowledge-base change tool). The owner
chose "Yes, build and push (Recommended)" for the plan that runs this
proof through a mailbox command before the tool reaches the agents.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import setup_harmonization_2 as setup  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TIMEOUT_SECONDS = 1800
NO_TOOL = ("The harmonization-2 checkout has no {name} at {path}. Run "
           "setup-harmonization-2 first, then kb-dry-run again.")
TIMED_OUT = "The dry run did not end in {seconds} seconds, so it was stopped."


def tool_path(repo: Path = REPO) -> Path:
    """kb_change.py of the harmonization-2 checkout beside ``repo``."""
    return (Path(setup.checkout_path(repo)) / "Codes" / "harmonization"
            / "kb_change.py")


def main(argv: list[str] | None = None, runner=subprocess.run,
         repo: Path = REPO) -> int:
    """Run the dry run and return its exit code. The arguments (the
    survey slot of the request) are not read."""
    tool = tool_path(repo)
    if not tool.is_file():
        print(NO_TOOL.format(name=tool.name, path=tool), flush=True)
        return 1
    print(f"Running {tool} --dry-run. It is free: no model call, no push "
          "and no pull request.", flush=True)
    try:
        result = runner([sys.executable, str(tool), "--dry-run"],
                        cwd=str(tool.parents[2]), stdin=subprocess.DEVNULL,
                        timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        print(TIMED_OUT.format(seconds=TIMEOUT_SECONDS), flush=True)
        return 124
    except OSError as error:
        print(f"The dry run did not start: {error}", flush=True)
        return 127
    return int(result.returncode)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
