#!/usr/bin/env python3
"""Run requested pipeline commands on THIS machine, through git.

    python3 watch_and_run.py            one tick: pull, run, push
    python3 watch_and_run.py --status-only
                                        push exit status, keep logs local

Meant to be called every few minutes by the operating system's own
scheduler (Windows Task Scheduler, or cron). Each tick:

  1. git pull. New requests arrive as files under runs/requests/.
  2. For each request with no result yet: run the named command on the
     named survey, with NO keyboard attached. Every consent question in
     the pipeline treats no answer as no, so a requested run can look
     and report but can never change survey files or spend money.
  3. Write what happened under runs/results/<id>/: the full console
     output, a small status file, copies of the run logs and key
     reports, and a one-page brief.md summary (see digest.py).
     Commit and push, so the requesting machine can pull and read
     the trace.
  4. Rewrite runs/.last_tick.txt: the time and what the tick did,
     including a crash. The file stays local, never pushed. It is the
     robot's proof of life; a glance at it answers "is the watcher
     alive?". A tick that leaves because another tick still holds the
     lock does not touch the file; the running tick owns it.

Only the commands on the allowlist run, with their own launchers; a
request never carries a program of its own. --no-chat is always added
for the two pipeline commands: a chat with no keyboard is a hang.

Windows Task Scheduler setup (run once; spell the repo path out in
full, and keep the repo at a path WITHOUT spaces, because %CD% does
not expand in PowerShell and a spaced path breaks schtasks quoting):

  schtasks /Create /TN "GLD watcher" /SC MINUTE /MO 5
    /TR "cmd /c cd /d C:\\path\\to\\gld-ai-agent && python Codes\\remote\\watch_and_run.py"
"""
from __future__ import annotations

import argparse
import json
import os
import time
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REQUESTS = REPO / "runs" / "requests"
RESULTS = REPO / "runs" / "results"
LOCK = REPO / "runs" / ".watcher.lock"
HEARTBEAT = REPO / "runs" / ".last_tick.txt"
RUN_TIMEOUT_SECONDS = 2 * 60 * 60

# What a request may run, and how this machine launches it. A request
# names one of these keys and nothing else; the request file itself is
# data, never a program.
def _launchers() -> dict[str, list[str]]:
    codes = REPO / "Codes"
    return {
        "harmonization-readiness":
            [sys.executable, str(codes / "readiness" / "run_readiness.py")],
        "harmonization-prep":
            [sys.executable,
             str(codes / "readiness" / "run_harmonization_prep.py")],
        "dataset-relationships":
            [sys.executable,
             str(codes / "relationships" / "dataset_relationships.py")],
        "survey-board":
            [sys.executable,
             str(codes / "readiness" / "survey_board.py")],
        "setup-shortcuts":
            [sys.executable, str(codes / "remote" / "setup_shortcuts.py")],
    }


# Maintenance commands act on this machine's own setup, not on a
# survey: no --no-chat, and no survey reports to carry back.
MAINTENANCE_COMMANDS = frozenset({"setup-shortcuts"})

# These commands have no chat, so --no-chat would be an unknown
# argument and an instant error.
NO_CHAT_EXEMPT = frozenset({"dataset-relationships", "survey-board"}) \
    | MAINTENANCE_COMMANDS

# These commands get an --out folder inside the result, so their own
# reports ride back with the console.
OUT_SUBDIR = {"dataset-relationships": "relationships",
              "survey-board": "board"}

# The artifact copy sweeps the WHOLE tree under the request's survey
# path for files with artifact names. The board's survey path is a
# contributor root holding many surveys, so that sweep would push
# every survey's reports and collapse same-named files onto one
# target path. The board carries back only its own --out files.
NO_ARTIFACT_COPY = MAINTENANCE_COMMANDS | frozenset({"survey-board"})


# The flags a request may carry, per command. A remote run can look
# and report, never spend or change, so every flag that pre-consents
# a billable step or a file change (--live, --labels-live, --force)
# stays off this list. A flag with a value glued on ("--x=y") is
# judged by the name before the "=".
#
# --verify-assembly is on prep's list because the verification run is
# free and writes only reports under Work: no model call, no change to
# the survey's data or documents. The same doctrine admits prep's
# --force, which only overrides the readiness gate.
ALLOWED_REQUEST_FLAGS = {
    "harmonization-readiness": frozenset({"--no-chat", "--no-docs"}),
    "harmonization-prep": frozenset({"--no-chat", "--force",
                                     "--verify-assembly"}),
    "dataset-relationships": frozenset(),
    "survey-board": frozenset(),
    "setup-shortcuts": frozenset(),
}

# A flag that spends money runs ONLY when the request itself records
# the person's consent for it. The request is written by a person,
# committed under their name, and kept in git, so the consent has an
# author and a date the way a typed yes has a keyboard. These flags
# never join ALLOWED_REQUEST_FLAGS; the recorded consent is the only
# door.
BILLABLE_FLAGS = {"--labels-live": "labels",
                  "--interpret-live": "interpretation"}


def _allowed_flags(request: dict) -> frozenset:
    base = ALLOWED_REQUEST_FLAGS.get(str(request.get("command") or ""),
                                     frozenset())
    consented = set(request.get("billable_ok") or [])
    extra = {flag for flag, kind in BILLABLE_FLAGS.items()
             if kind in consented}
    return frozenset(base | extra)


# Reports worth carrying back beside the console output. Metadata about
# the survey (names, counts, verdicts), never the data itself.
ARTIFACT_NAMES = ("data_log.md", "doc_log.md", "data_check.md",
                  "dataset_relationships.md", "variable_completeness.md",
                  "proposed_actions.json", "stata_input_preparation.md",
                  "review_table.md", "doc_check_screen.json",
                  "run_all.log", "variable_completeness.json",
                  "dataset_relationships.json",
                  "document_label_proposals.json",
                  "document_label_proposals.md",
                  "apply_labels_FROM_DOCS_PROPOSED.do",
                  "apply_labels_PROPOSED.do",
                  "DatasetAssembly_PROPOSED.do",
                  "assembly_verification.json",
                  "assembly_verification.md",
                  "DatasetAssembly_VERIFY.do",
                  "merge_investigations.json",
                  "merge_investigations.md",
                  "dataset_interpretation.json",
                  "dataset_interpretation.md")


def pending_requests() -> list[dict]:
    """Requests with no result yet, oldest first."""
    out: list[dict] = []
    if not REQUESTS.is_dir():
        return out
    for path in sorted(REQUESTS.glob("*.json")):
        try:
            request = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        run_id = str(request.get("id") or path.stem)
        request["id"] = run_id
        if not (RESULTS / run_id / "status.json").exists():
            out.append(request)
    return out


def _console_output(stdout, stderr) -> str:
    # TimeoutExpired can carry bytes even when the runner uses text=True.
    def as_text(value) -> str:
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return value or ""

    out, err = as_text(stdout), as_text(stderr)
    return out + ("\n--- stderr ---\n" + err if err else "")


def run_request(request: dict, runner=subprocess.run,
                push_logs: bool = True) -> dict:
    """Run one request. Writes runs/results/<id>/ and returns the status."""
    run_id = request["id"]
    out_dir = RESULTS / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    status: dict = {
        "id": run_id,
        "machine": platform.node(),
        "platform": platform.platform(),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    if request.get("billable_ok"):
        # The result echoes the consent it ran under, so the record
        # of who authorized the spend travels with the output.
        status["billable_ok"] = list(request["billable_ok"])
        status["requested_by"] = request.get("requested_by")
    launcher = _launchers().get(str(request.get("command") or ""))
    survey = Path(str(request.get("survey") or ""))
    extra = [str(a) for a in (request.get("args") or [])]
    if launcher is None:
        status["exit_code"] = None
        status["refused"] = (f"{request.get('command')!r} is not a command "
                            "requests may run")
    elif not survey.is_dir():
        status["exit_code"] = None
        status["refused"] = f"no folder at {survey} on this machine"
    elif any(not a.startswith("-") for a in extra):
        status["exit_code"] = None
        status["refused"] = "request args must be flags (start with -)"
    elif any(a.split("=", 1)[0] not in _allowed_flags(request)
             for a in extra):
        allowed = sorted(_allowed_flags(request))
        status["exit_code"] = None
        status["refused"] = (
            "a request may carry only flags that keep the run "
            "look-and-report: "
            + (", ".join(allowed) if allowed else "none for this command")
            + ". A flag that pre-consents spending or file changes "
            "needs a person at this keyboard.")
    else:
        command = [*launcher, str(survey), *extra]
        name = str(request.get("command") or "")
        if name not in NO_CHAT_EXEMPT and "--no-chat" not in extra:
            # A chat with no keyboard is a hang, not a conversation.
            command.append("--no-chat")
        subdir = OUT_SUBDIR.get(name)
        if subdir and "--out" not in extra:
            command += ["--out", str(out_dir / subdir)]
        status["command"] = command
        try:
            # The child learns its whole time budget from the
            # environment, so a long step near the end of the window
            # (the assembly verification) can skip itself honestly
            # instead of being killed mid-run.
            env = {**os.environ,
                   "GLD_RUN_TIMEOUT_SECONDS": str(RUN_TIMEOUT_SECONDS)}
            completed = runner(command, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=RUN_TIMEOUT_SECONDS,
                              stdin=subprocess.DEVNULL, env=env)
            status["exit_code"] = completed.returncode
            console = _console_output(completed.stdout, completed.stderr)
        except subprocess.TimeoutExpired as exc:
            status["exit_code"] = None
            status["timed_out"] = True
            status["timeout_seconds"] = RUN_TIMEOUT_SECONDS
            status["error"] = (f"run exceeded {RUN_TIMEOUT_SECONDS}s timeout; "
                               "stopped before completion")
            console = _console_output(exc.output, exc.stderr)
        except Exception as exc:  # noqa: BLE001 - the status must be written
            status["exit_code"] = None
            status["error"] = f"{type(exc).__name__}: {exc}"
            console = ""
        if push_logs:
            (out_dir / "console.log").write_text(console, encoding="utf-8")
            if name not in NO_ARTIFACT_COPY:
                _copy_artifacts(survey, out_dir)
        else:
            local = out_dir / "console.local.log"
            local.write_text(console, encoding="utf-8")
            status["note"] = ("--status-only: the console log stays on "
                             "this machine at " + str(local))
    status["finished_at"] = datetime.now(timezone.utc).isoformat()
    (out_dir / "status.json").write_text(
        json.dumps(status, indent=2, default=str) + "\n", encoding="utf-8")
    return status


def _copy_artifacts(survey: Path, out_dir: Path) -> None:
    """Copy the run's own reports beside the console output."""
    artifacts = out_dir / "artifacts"
    for path in sorted(survey.rglob("*")):
        if path.name in ARTIFACT_NAMES and path.is_file():
            rel = path.relative_to(survey)
            target = artifacts / Path(*rel.parts[-3:])
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(path, target)
            except OSError:
                continue


def _write_brief(out_dir: Path) -> None:
    """Summarize the result into brief.md before it is committed.

    A digest fault must not stop the tick: the result still carries
    status.json and console.log, so the error is only printed. The
    import sits inside the function so a broken or missing digest
    module cannot stop the watcher from starting.
    """
    try:
        import digest
        digest.write_brief(out_dir)
    except Exception as exc:  # noqa: BLE001 - the tick must go on
        print(f"could not write brief.md for {out_dir.name}: "
              f"{type(exc).__name__}: {exc}", file=sys.stderr)


def _git(*args: str) -> int:
    """Run git the unattended way.

    GIT_ASK_YESNO=false: on Windows, git asks "Deletion of directory
    failed. Should I try again?" when another program holds a lock on
    a file git is tidying up. The repository once lived in a
    OneDrive-synced folder and hit exactly this; any sync client or
    virus scanner can do the same. A scheduled tick has nobody to
    answer, so git must take no and move on; the leftover is
    harmless. gc.auto=0 skips that tidy-up during ticks entirely.
    A person runs git gc by hand when needed.
    """
    env = {**os.environ, "GIT_ASK_YESNO": "false",
           "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.run(["git", "-c", "gc.auto=0", *args],
                          cwd=REPO, env=env).returncode


def _write_heartbeat(text: str) -> None:
    """One line of proof that the robot ticked. Local only, never pushed.

    The write goes to a scratch file first and then replaces the real
    one in a single step, so a reader (or the sync client) never sees
    a half-written heartbeat.
    """
    try:
        stamp = datetime.now(timezone.utc).astimezone().isoformat(
            timespec="seconds")
        scratch = HEARTBEAT.with_name(HEARTBEAT.name + ".tmp")
        scratch.write_text(f"last tick: {stamp}\n{text}\n",
                           encoding="utf-8")
        os.replace(scratch, HEARTBEAT)
    except OSError as exc:
        print(f"could not write the heartbeat: {exc}", file=sys.stderr)


def _acquire_lock():
    """Take the one-tick-at-a-time lock, or return None.

    A tick killed mid-run (power loss, a forced stop) skips its
    cleanup and leaves the lock behind, and every later tick would
    bounce off it forever. So a lock older than the run limit plus a
    margin counts as abandoned and is removed. A live long tick
    refreshes the lock's timestamp between requests, so it is never
    mistaken for a dead one.
    """
    for _ in range(2):
        try:
            return LOCK.open("x")
        except FileExistsError:
            try:
                age = time.time() - LOCK.stat().st_mtime
            except OSError:
                continue  # the lock vanished under us; try once more
            if age <= RUN_TIMEOUT_SECONDS + 600:
                return None
            print("removing an abandoned lock; a previous tick died "
                  "holding it.")
            LOCK.unlink(missing_ok=True)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status-only", action="store_true",
                        help="Push only status.json; the console log and "
                             "artifacts stay on this machine.")
    parser.add_argument("--no-git", action="store_true",
                        help="Process requests already on disk; no pull, "
                             "no push (for tests and dry tries).")
    args = parser.parse_args(argv)

    # One watcher at a time: overlapping scheduler ticks must not run
    # the same request twice.
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock = _acquire_lock()
    if lock is None:
        print("another tick is still running; leaving.")
        return 0
    try:
        _write_heartbeat("tick in progress.")
        if not args.no_git and _git("pull", "--ff-only") != 0:
            print("git pull failed; not running anything on a stale tree.",
                  file=sys.stderr)
            _write_heartbeat("git pull failed; did not run.")
            return 1
        ran = []
        failed = False
        for request in pending_requests():
            print(f"running {request['id']} ...")
            status = run_request(request,
                                 push_logs=not args.status_only)
            if not args.status_only:
                # A brief quotes console lines and report numbers, so
                # --status-only (keep the logs local) skips it too.
                _write_brief(RESULTS / request["id"])
            if status.get("timed_out"):
                word = f"timed out: {status.get('error')}"
            elif status.get("refused"):
                word = f"refused: {status['refused']}"
            elif status.get("error"):
                word = f"failed: {status['error']}"
            elif status.get("exit_code") is not None:
                word = f"exit {status['exit_code']}"
            else:
                word = "incomplete: no exit code"
            failed = failed or status.get("exit_code") != 0 or bool(
                status.get("timed_out") or status.get("refused")
                or status.get("error"))
            print(f"  {word}")
            ran.append((request["id"], word))
            try:
                os.utime(LOCK)  # a long tick must not look abandoned
            except OSError:
                pass
        summary = "; ".join(f"{rid}: {word}" for rid, word in ran)
        if ran and not args.no_git:
            _git("add", str(RESULTS))
            if _git("commit", "-m", f"Run results: {summary}"[:200]) == 0:
                if _git("push") != 0:
                    # Someone pushed meanwhile; take theirs, then ours.
                    _git("pull", "--rebase")
                    _git("push")
        if ran:
            _write_heartbeat(f"processed {summary}")
        else:
            print("nothing to run.")
            _write_heartbeat("nothing to run.")
    except Exception as exc:
        # The heartbeat must not miss the one outcome it exists for.
        _write_heartbeat(f"tick crashed: {type(exc).__name__}: {exc}")
        raise
    finally:
        lock.close()
        LOCK.unlink(missing_ok=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
