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

import os
import signal
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import setup_harmonization_2 as setup  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
# CHANGED (2026-10-10, K4 run 5): 1800 seconds was too short. The laptop
# ran the steps before C7 in about 230 s and the C7 test files 14 to 25
# times slower than the Mac. kb_change.py now gives the dry run 3000
# seconds (DRY_RUN_SECONDS), so this limit is above it. The watcher stops
# a run after 2 hours.
TIMEOUT_SECONDS = 3300
NO_TOOL = ("The harmonization-2 checkout has no {name} at {path}. Run "
           "setup-harmonization-2 first, then kb-dry-run again.")
TIMED_OUT = ("The dry run did not end in {seconds} seconds, so it was stopped "
             "with every process it started.")


def _kill_tree(proc: subprocess.Popen) -> None:
    """End the process and every process it started.

    CHANGED (2026-10-10, K4 run 3): the dry run ran past the limit, and only
    the first process stopped; its pytest child could keep running on the
    laptop. On Windows, taskkill /T ends the whole tree. Elsewhere the
    child runs in its own process group, and the group gets SIGKILL."""
    if os.name == "nt":
        # The pattern of console_capture._stop_process: the absolute path of
        # taskkill, and the direct child is still stopped if taskkill fails.
        taskkill = (Path(os.environ.get("SystemRoot", r"C:\Windows"))
                    / "System32" / "taskkill.exe")
        try:
            subprocess.run([str(taskkill), "/PID", str(proc.pid), "/T", "/F"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=60, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    if proc.poll() is None:
        try:
            proc.kill()
        except (ProcessLookupError, OSError):
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


def run_tree(command: list[str], *, cwd: str, timeout: float) -> int:
    """Run ``command`` with no input, wait at most ``timeout`` seconds, and
    end its whole process tree on a timeout (then raise TimeoutExpired)."""
    extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
             if os.name == "nt" else {"start_new_session": True})
    proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, **extra)
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        raise


def tool_path(repo: Path = REPO) -> Path:
    """kb_change.py of the harmonization-2 checkout beside ``repo``."""
    return (Path(setup.checkout_path(repo)) / "Codes" / "harmonization"
            / "kb_change.py")


def main(argv: list[str] | None = None, runner=run_tree,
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
                        cwd=str(tool.parents[2]), timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        print(TIMED_OUT.format(seconds=TIMEOUT_SECONDS), flush=True)
        return 124
    except OSError as error:
        print(f"The dry run did not start: {error}", flush=True)
        return 127
    return int(getattr(result, "returncode", result))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
